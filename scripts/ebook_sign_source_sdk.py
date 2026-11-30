#!/usr/bin/env python3
"""Sign only the pinned source-built ORT XCFramework on a disposable macOS host.

Secrets: EBOOK_SDK_P12_BASE64, EBOOK_SDK_P12_PASSWORD. Public pins:
EBOOK_SDK_EXPECTED_TEAM_ID, EBOOK_SDK_EXPECTED_CERT_SHA1.
No certificate creation, App signing, upload, keychain search-list replacement,
or raw subprocess output. Source receipt stays unchanged; evidence is separate.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import plistlib
import re
import secrets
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


def run(args, code, *, input=None, cwd=None):
    # Neither shell tracing nor child processes inherit the encoded P12/password
    # or unrelated ASC credentials. security's import API requires -P in argv;
    # it is confined to this disposable runner and never logged by this helper.
    env = {k: os.environ[k] for k in ('HOME', 'TMPDIR', 'USER', 'LOGNAME', 'LANG', 'LC_ALL', 'SECURITYSESSIONID')
           if k in os.environ}
    env['PATH'] = '/usr/bin:/bin:/usr/sbin:/sbin'
    result = subprocess.run(args, input=input, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            timeout=120, env=env, cwd=cwd, check=False)
    require(result.returncode == 0, code)
    require(len(result.stdout) + len(result.stderr) <= 1024 * 1024, 'TOOL_OUTPUT_LIMIT')
    return result.stdout + result.stderr


def verify_signed(package, team, identity, temporary):
    """Read back the exact Apple signature and its actual leaf certificate."""
    payload = verify_package(package, signed=True)
    framework = package.resolve() / 'onnxruntime.xcframework'
    for row in payload['binaries']:
        arch = run(['/usr/bin/lipo', '-archs', str(package / row['path'])], 'ACTUAL_SLICE_ARCH').decode().strip()
        require(arch == row['architecture'], 'ACTUAL_SLICE_ARCH_MISMATCH')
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
    return {**payload, 'schema': 'ebook-source-sdk-signature-v1', 'status': 'PASS_SIGNED_SOURCE_SDK',
            'signature_verification': 'CODESIGN_STRICT_APPLE_ANCHOR_AND_TEAM',
            'team_id': team, 'signer_certificate_sha256': digest(leaf),
            'secure_timestamp': True, 'resource_seal_sha256': digest(sealed),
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


def sign(package, environ):
    require(platform.system() == 'Darwin', 'MACOS_REQUIRED')
    before = verify_package(package)
    team, identity, password, data = credentials(environ)
    framework = package.resolve() / 'onnxruntime.xcframework'
    require(not (framework / '_CodeSignature').exists(), 'SOURCE_SDK_ALREADY_SIGNED')
    with tempfile.TemporaryDirectory(prefix='ebook-sdk-sign-') as directory:
        temporary = Path(directory)
        p12, keychain = temporary / 'identity.p12', temporary / 'isolated.keychain-db'
        p12.write_bytes(data); p12.chmod(0o600)
        keychain_password = secrets.token_urlsafe(36)
        created = False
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
            run(['/usr/bin/codesign', '--timestamp', '--sign', identity, '--keychain', str(keychain), str(framework)],
                'SDK_CODESIGN')
            evidence = verify_signed(package, team, identity, temporary)
            require(before == {k: evidence[k] for k in before}, 'SDK_SIGNING_CHANGED_SOURCE_PAYLOAD')
        finally:
            if created or keychain.exists():
                # Failure to remove a temporary private-key store is a failure,
                # never a successful signing receipt. No login keychain touched.
                run(['/usr/bin/security', 'delete-keychain', str(keychain)], 'KEYCHAIN_CLEANUP')
    return {**evidence, 'operation': 'SIGN', 'private_key_material': 'REMOVED_AFTER_SIGNING',
            'temporary_keychain_cleanup': 'VERIFIED_REMOVED'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-package', required=True, type=Path)
    parser.add_argument('--evidence', required=True, type=Path)
    parser.add_argument('--verify-only', action='store_true', help='Verify a previously signed SDK without PKCS12 secrets')
    args = parser.parse_args()
    require(not args.evidence.exists() and not args.evidence.is_symlink(), 'EVIDENCE_ALREADY_EXISTS')
    require(not args.evidence.resolve().is_relative_to(args.source_package.resolve()), 'EVIDENCE_OUTSIDE_PACKAGE_REQUIRED')
    report = verify_only(args.source_package, os.environ) if args.verify_only else sign(args.source_package, os.environ)
    args.evidence.parent.mkdir(parents=True, exist_ok=True)
    with args.evidence.open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(report, indent=2, sort_keys=True) + '\n')
    print('EBOOK_SOURCE_SDK_SIGNATURE ' + json.dumps(report, sort_keys=True))


if __name__ == '__main__':
    def interrupted(_number, _frame):
        raise SigningError('SIGNING_INTERRUPTED')
    signal.signal(signal.SIGTERM, interrupted)
    try:
        main()
    except SigningError as error:
        print('EBOOK_SOURCE_SDK_SIGNATURE_BLOCKED ' + str(error))
        raise SystemExit(2)
    except KeyboardInterrupt:
        print('EBOOK_SOURCE_SDK_SIGNATURE_BLOCKED SIGNING_INTERRUPTED')
        raise SystemExit(2)
    except Exception:
        print('EBOOK_SOURCE_SDK_SIGNATURE_BLOCKED PRIVATE_DETAIL_SUPPRESSED')
        raise SystemExit(2)
