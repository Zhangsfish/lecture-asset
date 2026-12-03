#!/usr/bin/env python3
"""Sign only the pinned source-built ORT XCFramework on a disposable macOS host.

Secrets: EBOOK_SDK_P12_BASE64, EBOOK_SDK_P12_PASSWORD. Public pins:
EBOOK_SDK_EXPECTED_TEAM_ID, EBOOK_SDK_EXPECTED_CERT_SHA1.
No certificate creation, App signing, upload, permanent keychain changes or raw
subprocess output. Signing temporarily registers the isolated keychain and
restores the exact original search list. Source receipt and payload stay unchanged.
"""
from __future__ import annotations

import argparse
import base64
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import plistlib
import re
import secrets
import shlex
import signal
import subprocess
import tempfile

SOURCE_SHA = '33ca9628233dc8f002435e868d4c2e9f82766ca1'
DEPS_SHA = '894bd3f342b9fa570301f1a62830751e50657ec98a22b210d176b7dbb354ccc2'
SOURCE_MATERIALS = {
    'ORT-LICENSE.txt': '2f07c72751aed99790b8a4869cf2311df85a860b22ded05fa22803587a48922c',
    'ORT-ThirdPartyNotices.txt': '0e07b95f3a8d6230037707c5c4a2b554d12c4cb67369669ac255635528ffcee2',
}
MAX_FILE = 256 * 1024 * 1024
SECRET_ENV = ('EBOOK_SDK_P12_BASE64', 'EBOOK_SDK_P12_PASSWORD')


class SigningError(Exception):
    """Only fixed error codes, never a command, path, secret or raw tool output."""

    def __init__(self, code, diagnostic=None):
        super().__init__(code)
        self.code = code
        self.diagnostic = diagnostic or {}


def require(condition, code):
    if not condition:
        raise SigningError(code)


def digest(path, algorithm='sha256'):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def package_file(package, relative):
    require(isinstance(relative, str), 'PACKAGE_PATH')
    parts = PurePosixPath(relative)
    require(parts.parts and not parts.is_absolute() and '..' not in parts.parts and '\\' not in relative,
            'PACKAGE_PATH')
    target = package.joinpath(*parts.parts)
    require(not any(package.joinpath(*parts.parts[:i]).is_symlink() for i in range(1, len(parts.parts) + 1)),
            'PACKAGE_SYMLINK')
    require(target.is_file() and target.resolve().is_relative_to(package), 'PACKAGE_FILE')
    return target


def verify_package(package, signed=False):
    """Bind every payload file to the original build receipt, including slices."""
    require(package.is_dir() and not package.is_symlink(), 'PACKAGE_DIRECTORY')
    package = package.resolve()
    receipt_path = package_file(package, 'SOURCE_RUNTIME.json')
    require(receipt_path.stat().st_size <= 1024 * 1024, 'RECEIPT_SIZE')
    receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
    expected = {'schema': 'ebook-source-runtime-v1', 'status': 'PASS_SOURCE_BUILD_AND_C_API_LINK',
                'source_sha': SOURCE_SHA, 'deps_sha256': DEPS_SHA, 'runtime_version': '1.28.2',
                'configuration': 'Release', 'execution_provider': 'CPU'}
    require(all(receipt.get(k) == v for k, v in expected.items()) and receipt.get('minimal_build') is False
            and receipt.get('telemetry_requested') is False, 'PINNED_SOURCE_RECEIPT')
    require(receipt.get('source_repository') in ('https://github.com/microsoft/onnxruntime.git',
                                                'https://github.com/csukuangfj/onnxruntime.git'), 'SOURCE_REPOSITORY')
    files = receipt.get('output_files')
    require(isinstance(files, list) and 1 <= len(files) <= 512, 'OUTPUT_FILE_LIST')
    declared = {}
    for row in files:
        require(isinstance(row, dict) and isinstance(row.get('path'), str) and row['path'] not in declared,
                'OUTPUT_PATH_DUPLICATE')
        path = package_file(package, row['path'])
        require(type(row.get('bytes')) is int and 0 < row['bytes'] <= MAX_FILE
                and isinstance(row.get('sha256'), str) and re.fullmatch(r'[0-9a-f]{64}', row['sha256']), 'OUTPUT_FIELDS')
        require(path.stat().st_size == row['bytes'] and digest(path) == row['sha256'], 'OUTPUT_HASH')
        declared[row['path']] = row
    require(sum(row['bytes'] for row in declared.values()) <= 768 * 1024 * 1024, 'PACKAGE_SIZE')
    require(all(declared.get(name, {}).get('sha256') == checksum for name, checksum in
                {**SOURCE_MATERIALS, 'ORT-deps.txt': DEPS_SHA}.items()), 'PINNED_SOURCE_MATERIALS')
    actual = set()
    for path in package.rglob('*'):
        require(not path.is_symlink(), 'PACKAGE_SYMLINK')
        if path.is_file():
            relative = path.relative_to(package).as_posix()
            if signed and relative.startswith('onnxruntime.xcframework/_CodeSignature/'):
                require(path.stat().st_size <= 4 * 1024 * 1024, 'SIGNATURE_SIZE')
                continue
            actual.add(relative)
    require(actual == set(declared) | {'SOURCE_RUNTIME.json'}, 'UNEXPECTED_PACKAGE_FILE')
    info = plistlib.loads(package_file(package, 'onnxruntime.xcframework/Info.plist').read_bytes())
    libraries, slices = info.get('AvailableLibraries'), receipt.get('slices')
    require(isinstance(libraries, list) and len(libraries) == 2 and isinstance(slices, list) and len(slices) == 2,
            'TWO_SLICES_REQUIRED')
    binaries, variants = [], set()
    for library in libraries:
        variant = library.get('SupportedPlatformVariant')
        require(library.get('SupportedPlatform') == 'ios' and variant in (None, 'simulator') and variant not in variants,
                'SDK_PLATFORM')
        variants.add(variant)
        identifier = library.get('LibraryIdentifier')
        require(isinstance(identifier, str) and re.fullmatch(r'[A-Za-z0-9_-]+', identifier)
                and library.get('LibraryPath') == 'onnxruntime.framework', 'SDK_LIBRARY_PATH')
        relative = f'onnxruntime.xcframework/{identifier}/onnxruntime.framework/onnxruntime'
        require(relative in declared, 'SLICE_NOT_DECLARED')
        row = declared[relative]
        matches = [s for s in slices if s.get('platform') == ('iphonesimulator' if variant else 'iphoneos')]
        require(len(matches) == 1 and matches[0].get('binary_sha256') == row['sha256']
                and matches[0].get('binary_bytes') == row['bytes'], 'SLICE_RECEIPT_HASH')
        architectures = library.get('SupportedArchitectures')
        require(architectures == [matches[0].get('architecture')] and architectures[0] in ('arm64', 'x86_64')
                and (variant == 'simulator' or architectures == ['arm64']), 'SLICE_ARCHITECTURE')
        binaries.append({'path': relative, 'sha256': row['sha256'], 'bytes': row['bytes'],
                         'architecture': architectures[0]})
    return {'source_sha': SOURCE_SHA, 'source_receipt_sha256': digest(receipt_path), 'binaries': binaries,
            'payload_files_verified': len(declared)}


def signer_pins(environ):
    team = environ.get('EBOOK_SDK_EXPECTED_TEAM_ID', '')
    fingerprint = environ.get('EBOOK_SDK_EXPECTED_CERT_SHA1', '').upper()
    require(re.fullmatch(r'[A-Z0-9]{10}', team or '') and re.fullmatch(r'[0-9A-F]{40}', fingerprint or ''),
            'PUBLIC_SIGNER_PINS')
    return team, fingerprint


def credentials(environ):
    team, fingerprint = signer_pins(environ)
    password = environ.get('EBOOK_SDK_P12_PASSWORD', '')
    encoded = environ.get('EBOOK_SDK_P12_BASE64', '')
    require(0 < len(password) <= 4096 and '\0' not in password and '\n' not in password
            and 0 < len(encoded) <= 3 * 1024 * 1024, 'CREDENTIAL_INPUT')
    try:
        data = base64.b64decode(''.join(encoded.split()), validate=True)
    except (ValueError, UnicodeError) as error:
        raise SigningError('PKCS12_BASE64') from error
    require(0 < len(data) <= 2 * 1024 * 1024, 'PKCS12_SIZE')
    return team, fingerprint, password, data


def signing_failure(output, returncode):
    """Allowlisted classifications, never raw errors, paths, names or arguments."""
    rules = [
        (b'user interaction is not allowed', 'KEYCHAIN_INTERACTION_NOT_ALLOWED', 'user interaction is not allowed'),
        (b'errsecinteractionnotallowed', 'KEYCHAIN_INTERACTION_NOT_ALLOWED', 'errSecInteractionNotAllowed'),
        (b'errsecinternalcomponent', 'PRIVATE_KEY_ACCESS_OR_TRUST_UNRESOLVED', 'errSecInternalComponent'),
        (b'unable to build chain to self-signed root', 'CERTIFICATE_CHAIN_TRUST', 'unable to build chain to self-signed root'),
        (b'cssmerr_tp_not_trusted', 'CERTIFICATE_CHAIN_TRUST', 'CSSMERR_TP_NOT_TRUSTED'),
        (b'no identity found', 'SIGNING_IDENTITY_UNAVAILABLE', 'no identity found'),
        (b'the specified item could not be found in the keychain', 'KEYCHAIN_ITEM_UNAVAILABLE', 'keychain item could not be found'),
        (b'resource fork, finder information, or similar detritus not allowed', 'RESOURCE_METADATA_REJECTED', 'resource fork or Finder metadata not allowed'),
        (b'bundle format', 'BUNDLE_FORMAT_REJECTED', 'bundle format'),
        (b'cssmerr_tp_cert_expired', 'CERTIFICATE_EXPIRED', 'CSSMERR_TP_CERT_EXPIRED'),
        (b'certificate has expired', 'CERTIFICATE_EXPIRED', 'certificate has expired'),
        (b'timestamp service', 'TIMESTAMP_SERVICE_UNAVAILABLE', 'timestamp service'),
        (b'timestamp server', 'TIMESTAMP_SERVICE_UNAVAILABLE', 'timestamp server'),
        (b'unable to timestamp', 'TIMESTAMP_SERVICE_UNAVAILABLE', 'unable to timestamp'),
        (b'permission denied', 'FILESYSTEM_PERMISSION', 'permission denied'),
        (b'operation not permitted', 'FILESYSTEM_PERMISSION', 'operation not permitted'),
        (b'already signed', 'EXISTING_SIGNATURE', 'already signed'),
    ]
    bounded = output[:65536].lower()
    matches = [{'category': category, 'matched_phrase': phrase} for needle, category, phrase in rules if needle in bounded]
    return {'returncode': returncode, 'output_bytes': len(output), 'scan_truncated': len(output) > 65536,
            'matches': matches or [{'category': 'UNCLASSIFIED_CODESIGN_FAILURE', 'matched_phrase': 'NONE_ALLOWLISTED'}],
            'raw_output_disclosed': False, 'command_arguments_disclosed': False}


def run(args, code, *, input=None, cwd=None):
    # Neither shell tracing nor child processes inherit the encoded P12/password
    # or unrelated ASC credentials. security's import API requires -P in argv;
    # it is confined to this disposable runner and never logged by this helper.
    env = {k: os.environ[k] for k in ('HOME', 'TMPDIR', 'USER', 'LOGNAME', 'LANG', 'LC_ALL', 'SECURITYSESSIONID', 'DEVELOPER_DIR')
           if k in os.environ}
    env['PATH'] = '/usr/bin:/bin:/usr/sbin:/sbin'
    try:
        result = subprocess.run(args, input=input, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=120, env=env, cwd=cwd, check=False)
    except subprocess.TimeoutExpired as error:
        raise SigningError(code + '_TIMEOUT', {'timeout_seconds': 120, 'raw_output_disclosed': False}) from error
    if result.returncode != 0:
        diagnostic = signing_failure(result.stdout + result.stderr, result.returncode) if code == 'SDK_CODESIGN' else {}
        raise SigningError(code, diagnostic)
    require(len(result.stdout) + len(result.stderr) <= 1024 * 1024, 'TOOL_OUTPUT_LIMIT')
    return result.stdout + result.stderr


def verify_framework_signature(framework, team, identity, temporary):
    """Read back the exact Apple signature and its actual leaf certificate."""
    requirement = f'=anchor apple generic and certificate leaf[subject.OU] = "{team}"'
    run(['/usr/bin/codesign', '--verify', '--strict', '--verbose=2', '-R', requirement, str(framework)],
        'SDK_SIGNATURE_VERIFY')
    display = run(['/usr/bin/codesign', '--display', '--verbose=4', str(framework)], 'SDK_SIGNATURE_READBACK').decode()
    require(re.search(r'^TeamIdentifier=' + re.escape(team) + r'$', display, re.M), 'SDK_TEAM_MISMATCH')
    require(re.search(r'^Timestamp=(?!none\b).+', display, re.M), 'SDK_SECURE_TIMESTAMP_REQUIRED')
    run(['/usr/bin/codesign', '--display', '--extract-certificates', str(framework)],
        'SDK_SIGNER_CERTIFICATE', cwd=temporary)
    leaf = temporary / 'codesign0'
    require(leaf.is_file() and leaf.stat().st_size <= 65536 and digest(leaf, 'sha1').upper() == identity,
            'SDK_SIGNER_FINGERPRINT_MISMATCH')
    sealed = framework / '_CodeSignature/CodeResources'
    require(sealed.is_file() and not sealed.is_symlink(), 'SDK_RESOURCE_SEAL_MISSING')
    return {'signature_verification': 'CODESIGN_STRICT_APPLE_ANCHOR_AND_TEAM',
            'team_id': team, 'signer_certificate_sha256': digest(leaf),
            'secure_timestamp': True, 'resource_seal_sha256': digest(sealed)}


def verify_signed(package, team, identity, temporary):
    payload = verify_package(package, signed=True)
    for row in payload['binaries']:
        arch = run(['/usr/bin/lipo', '-archs', str(package / row['path'])], 'ACTUAL_SLICE_ARCH').decode().strip()
        require(arch == row['architecture'], 'ACTUAL_SLICE_ARCH_MISMATCH')
    signature = verify_framework_signature(package.resolve() / 'onnxruntime.xcframework', team, identity, temporary)
    return {**payload, **signature, 'schema': 'ebook-source-sdk-signature-v1', 'status': 'PASS_SIGNED_SOURCE_SDK',
            'source_payload_unchanged': True, 'original_build_receipt_unchanged': True,
            'signature_origin': 'OWNER_BUILT_AND_SIGNED_SOURCE_SDK_NOT_MICROSOFT_BINARY',
            'app_signing_and_export': 'NOT_PERFORMED', 'app_store_clearance': 'NOT_ESTABLISHED'}


def verify_only(package, environ):
    require(platform.system() == 'Darwin', 'MACOS_REQUIRED')
    team, identity = signer_pins(environ)
    with tempfile.TemporaryDirectory(prefix='ebook-sdk-verify-') as directory:
        evidence = verify_signed(package, team, identity, Path(directory))
    return {**evidence, 'operation': 'VERIFY_ONLY', 'private_key_material': 'NOT_USED',
            'temporary_keychain_cleanup': 'NOT_CREATED_VERIFY_ONLY'}


@contextmanager
def isolated_signing_identity(environ):
    """The identical temporary import/ACL/identity path serves both targets."""
    team, identity, password, data = credentials(environ)
    with tempfile.TemporaryDirectory(prefix='ebook-sdk-sign-') as directory:
        temporary = Path(directory)
        p12, keychain = temporary / 'identity.p12', temporary / 'isolated.keychain-db'
        p12.write_bytes(data); p12.chmod(0o600)
        keychain_password = secrets.token_urlsafe(36)
        created, failure = False, None
        try:
            info = run(['/usr/bin/openssl', 'pkcs12', '-info', '-noout', '-in', str(p12), '-passin', 'stdin'],
                       'PKCS12_DECRYPT_OR_FORMAT', input=(password + '\n').encode())
            require(b'shrouded keybag' in info.lower() and re.search(rb'\bMAC(?:\:|\s+Iteration)', info),
                    'ENCRYPTED_PKCS12_REQUIRED')
            run(['/usr/bin/security', 'create-keychain', '-p', keychain_password, str(keychain)], 'KEYCHAIN_CREATE')
            created = True
            run(['/usr/bin/security', 'unlock-keychain', '-p', keychain_password, str(keychain)], 'KEYCHAIN_UNLOCK')
            run(['/usr/bin/security', 'import', str(p12), '-k', str(keychain), '-P', password,
                 '-T', '/usr/bin/codesign', '-f', 'pkcs12'], 'KEYCHAIN_IMPORT')
            p12.unlink()
            run(['/usr/bin/security', 'set-key-partition-list', '-S', 'apple-tool:,apple:,codesign:',
                 '-s', '-k', keychain_password, str(keychain)], 'KEYCHAIN_PARTITION')
            found = run(['/usr/bin/security', 'find-identity', '-v', '-p', 'codesigning', str(keychain)], 'IDENTITY_READBACK')
            fingerprints = re.findall(rb'^\s*\d+\)\s+([0-9A-Fa-f]{40})\s', found, re.M)
            require(sum(v.decode().upper() == identity for v in fingerprints) == 1, 'PINNED_VALID_IDENTITY_REQUIRED')
            yield team, identity, keychain, temporary
        except SigningError as error:
            failure = error
            raise
        finally:
            if created or keychain.exists():
                # Failure to remove a temporary private-key store is a failure,
                # never a successful signing receipt. No login keychain touched.
                try:
                    run(['/usr/bin/security', 'delete-keychain', str(keychain)], 'KEYCHAIN_CLEANUP')
                except SigningError as error:
                    if failure:
                        error.diagnostic['preceding_failure'] = {'code': failure.code, 'diagnostic': failure.diagnostic}
                    raise
            if failure:
                failure.diagnostic['temporary_keychain_cleanup'] = 'VERIFIED_REMOVED' if created else 'NOT_CREATED'


def sign_framework(framework, identity, keychain):
    """One Apple XCFramework signing command for production and the sample."""
    command = ['/usr/bin/codesign', '--timestamp', '--sign', identity]
    if keychain is not None:
        command += ['--keychain', str(keychain)]
    command.append(str(framework))
    try:
        run(command, 'SDK_CODESIGN')
    except SigningError as error:
        error.diagnostic.update({'valid_identity_pin_matched': True, 'keychain_scope': 'TEMPORARY_ISOLATED',
                                 'explicit_keychain_argument': keychain is not None,
                                 'timestamp_requested': True, 'deep_signing_requested': False})
        raise


def sign(package, environ):
    require(platform.system() == 'Darwin', 'MACOS_REQUIRED')
    before = verify_package(package)
    framework = package.resolve() / 'onnxruntime.xcframework'
    require(not (framework / '_CodeSignature').exists(), 'SOURCE_SDK_ALREADY_SIGNED')
    with isolated_signing_identity(environ) as (team, identity, keychain, temporary):
        # This exact registered-search-list command passed the real diagnostic
        # probe. The expected SHA1 still selects one identity; actual signature
        # leaf, Apple anchor, Team and timestamp are independently read back.
        with temporary_signing_search_list(keychain) as search_context:
            sign_framework(framework, identity, None)
            evidence = verify_signed(package, team, identity, temporary)
            require(before == {k: evidence[k] for k in before}, 'SDK_SIGNING_CHANGED_SOURCE_PAYLOAD')
    return {**evidence, 'operation': 'SIGN', 'private_key_material': 'REMOVED_AFTER_SIGNING',
            'temporary_keychain_cleanup': 'VERIFIED_REMOVED',
            'identity_lookup': 'EXACT_SHA1_VIA_TEMPORARY_SEARCH_LIST', 'search_list_context': search_context}


@contextmanager
def temporary_signing_search_list(keychain):
    """Temporarily register the isolated keychain, preserving paths/order privately."""
    original = shlex.split(run(['/usr/bin/security', 'list-keychains', '-d', 'user'], 'SDK_SEARCH_LIST_READ').decode())
    require(0 < len(original) <= 32 and all(PurePosixPath(p).is_absolute() and '\0' not in p for p in original),
            'SDK_SEARCH_LIST_SHAPE')
    canonical = lambda paths: [os.path.realpath(p) for p in paths]
    target = os.path.realpath(str(keychain))
    original_canonical = canonical(original)
    updated = [str(keychain), *[p for p in original if os.path.realpath(p) != target]]
    context = {'original_keychain_count': len(original), 'requested_keychain_count': len(updated),
               'registered_keychain_count': 0, 'temporary_keychain_registered': False,
               'requested_canonical_list_matches': False, 'original_search_list_restored': False}
    try:
        run(['/usr/bin/security', 'list-keychains', '-d', 'user', '-s', *updated], 'SDK_SEARCH_LIST_SET')
        actual = shlex.split(run(['/usr/bin/security', 'list-keychains', '-d', 'user'], 'SDK_SEARCH_LIST_CONFIRM').decode())
        actual_canonical = canonical(actual)
        context.update({'registered_keychain_count': len(actual), 'temporary_keychain_registered': target in actual_canonical,
                        'requested_canonical_list_matches': actual_canonical == canonical(updated)})
        require(context['temporary_keychain_registered'] and context['requested_canonical_list_matches'],
                'SDK_SEARCH_LIST_SET_MISMATCH')
        yield context
    except SigningError as error:
        error.diagnostic['search_list_context'] = context
        raise
    finally:
        try:
            # Send the exact original paths/order back to security. Compare its
            # readback canonically because macOS normalizes /private/var aliases.
            run(['/usr/bin/security', 'list-keychains', '-d', 'user', '-s', *original], 'SDK_SEARCH_LIST_RESTORE')
            restored = shlex.split(run(['/usr/bin/security', 'list-keychains', '-d', 'user'], 'SDK_SEARCH_LIST_RECHECK').decode())
            context['original_search_list_restored'] = canonical(restored) == original_canonical
            require(context['original_search_list_restored'], 'SDK_SEARCH_LIST_RESTORE_MISMATCH')
        except SigningError as error:
            error.diagnostic['search_list_context'] = context
            raise


def probe_only(environ):
    """Compile and genuinely sign a disposable diagnostic sample, never ORT."""
    require(platform.system() == 'Darwin', 'MACOS_REQUIRED')
    from ebook_sdk_sign_probe import build_sample, sample_payload
    attempts = []
    with tempfile.TemporaryDirectory(prefix='ebook-sdk-probe-') as directory:
        for index in (1, 2):
            try:
                framework, build = build_sample(Path(directory) / f'attempt-{index}', run)
            except (ValueError, OSError) as error:
                raise SigningError('DIAGNOSTIC_SAMPLE_BUILD_CONTRACT') from error
            before = sample_payload(framework)
            search_context = None
            try:
                with isolated_signing_identity(environ) as (team, identity, keychain, temporary):
                    if index == 2:
                        with temporary_signing_search_list(keychain) as search_context:
                            # The diagnostic retry uses Apple's documented
                            # search-list identity lookup, still with exact SHA1.
                            sign_framework(framework, identity, None)
                            signature = verify_framework_signature(framework, team, identity, temporary)
                    else:
                        sign_framework(framework, identity, keychain)
                        signature = verify_framework_signature(framework, team, identity, temporary)
                    require(before == sample_payload(framework), 'DIAGNOSTIC_PAYLOAD_CHANGED')
            except SigningError as error:
                attempts.append({'attempt': index, 'search_list_augmented': index == 2, 'status': 'FAIL',
                                 'failure_code': error.code, 'diagnostic': error.diagnostic.copy()})
                categories = {m['category'] for m in error.diagnostic.get('matches', [])}
                keychain_related = categories & {'KEYCHAIN_INTERACTION_NOT_ALLOWED', 'PRIVATE_KEY_ACCESS_OR_TRUST_UNRESOLVED',
                                                'KEYCHAIN_ITEM_UNAVAILABLE', 'SIGNING_IDENTITY_UNAVAILABLE'}
                if index == 1 and error.code == 'SDK_CODESIGN' and keychain_related:
                    continue
                error.diagnostic['diagnostic_attempts'] = attempts
                raise
            attempts.append({'attempt': index, 'search_list_augmented': index == 2, 'status': 'PASS',
                             'search_list_restored': index == 2, 'search_list_context': search_context or {}})
            break
    return {'schema': 'ebook-sdk-signature-probe-v1', 'status': 'PASS_DIAGNOSTIC_SAMPLE',
            'scope': 'DIAGNOSTIC_SAMPLE', **build, **signature, 'sample_payload_sha256': before,
            'attempts': attempts, 'diagnostic_search_list_retry_used': len(attempts) == 2,
            'temporary_keychain_cleanup': 'VERIFIED_REMOVED', 'private_key_material': 'REMOVED_AFTER_SIGNING',
            'production_sdk_signature': 'NOT_TESTED', 'source_runtime_inference': 'NOT_TESTED',
            'app_signing_and_export': 'NOT_PERFORMED', 'app_store_clearance': 'NOT_ESTABLISHED'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-package', type=Path)
    parser.add_argument('--evidence', required=True, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--verify-only', action='store_true', help='Verify a previously signed SDK without PKCS12 secrets')
    mode.add_argument('--probe-only', action='store_true', help='Compile and really sign an isolated diagnostic sample, never ORT')
    args = parser.parse_args()
    if not args.probe_only and not args.source_package:
        parser.error('--source-package is required unless --probe-only is selected')
    if args.probe_only and args.source_package:
        parser.error('--probe-only does not accept a production source package')
    require(not args.evidence.exists() and not args.evidence.is_symlink(), 'EVIDENCE_ALREADY_EXISTS')
    if args.source_package:
        require(not args.evidence.resolve().is_relative_to(args.source_package.resolve()), 'EVIDENCE_OUTSIDE_PACKAGE_REQUIRED')
    try:
        report = (probe_only(os.environ) if args.probe_only else verify_only(args.source_package, os.environ)
                  if args.verify_only else sign(args.source_package, os.environ))
    except SigningError as error:
        if args.probe_only:
            failure = {'schema': 'ebook-sdk-signature-probe-v1', 'scope': 'DIAGNOSTIC_SAMPLE',
                       'status': 'FAIL_DIAGNOSTIC_SAMPLE', 'failure_code': error.code, 'diagnostic': error.diagnostic,
                       'production_sdk_signature': 'NOT_TESTED', 'app_store_clearance': 'NOT_ESTABLISHED'}
            args.evidence.parent.mkdir(parents=True, exist_ok=True)
            with args.evidence.open('x', encoding='utf-8') as stream:
                stream.write(json.dumps(failure, indent=2, sort_keys=True) + '\n')
        raise
    args.evidence.parent.mkdir(parents=True, exist_ok=True)
    with args.evidence.open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(report, indent=2, sort_keys=True) + '\n')
    prefix = 'EBOOK_SDK_SIGNATURE_PROBE ' if args.probe_only else 'EBOOK_SOURCE_SDK_SIGNATURE '
    print(prefix + json.dumps(report, sort_keys=True))


if __name__ == '__main__':
    def interrupted(_number, _frame):
        raise SigningError('SIGNING_INTERRUPTED')
    signal.signal(signal.SIGTERM, interrupted)
    try:
        main()
    except SigningError as error:
        print('EBOOK_SOURCE_SDK_SIGNATURE_BLOCKED ' + str(error))
        if error.diagnostic:
            print('EBOOK_SDK_TOOL_DIAGNOSTIC ' + json.dumps({'failure_code': error.code, **error.diagnostic}, sort_keys=True))
        raise SystemExit(2)
    except KeyboardInterrupt:
        print('EBOOK_SOURCE_SDK_SIGNATURE_BLOCKED SIGNING_INTERRUPTED')
        raise SystemExit(2)
    except Exception:
        print('EBOOK_SOURCE_SDK_SIGNATURE_BLOCKED PRIVATE_DETAIL_SUPPRESSED')
        raise SystemExit(2)
