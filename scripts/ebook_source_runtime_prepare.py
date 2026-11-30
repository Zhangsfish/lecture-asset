"""Prepare and verify the exact source-SDK input for the eBOOK signing bridge."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile

from ebook_public_contract import ContractError, require, source_contract


PACKAGE = Path('.local-test-data/s02b/source-runtime')
SOURCE_SHA = '33ca9628233dc8f002435e868d4c2e9f82766ca1'


def source_mode(operation, enabled, certificate_sha1):
    require(enabled in ('true', 'false'), 'INVALID_SOURCE_RUNTIME_FLAG')
    if enabled == 'true':
        require(operation in ('prepare-only', 'upload'), 'SOURCE_RUNTIME_BUILD_OPERATION_REQUIRED')
        require(not certificate_sha1 or re.fullmatch(r'[0-9a-fA-F]{40}', certificate_sha1),
                'SOURCE_RUNTIME_CERTIFICATE_FINGERPRINT_INVALID')
        require(operation != 'upload' or certificate_sha1, 'SOURCE_RUNTIME_UPLOAD_REQUIRES_SDK_SIGNATURE')


def source_framework_resources(root, app, framework):
    """Allow removal only of duplicate, byte-identical SDK privacy resources.

    The App's explicit host bundles remain in place. Unknown framework contents
    retain the existing no-removal behavior in ebook_prepare_archive.py.
    """
    materials = root / 'tools/suxin/privacy/source'
    mapping = {
        'PrivacyInfo.xcprivacy': ('ONNXRuntimePrivacy.bundle/PrivacyInfo.xcprivacy',
                                'ONNXRuntimePrivacy.bundle/PrivacyInfo.xcprivacy'),
        'ProtobufPrivacy.bundle/Info.plist': ('ProtobufPrivacy.bundle/Info.plist',
                                            'ProtobufPrivacy.bundle/Info.plist'),
        'ProtobufPrivacy.bundle/PrivacyInfo.xcprivacy': ('ProtobufPrivacy.bundle/PrivacyInfo.xcprivacy',
                                                      'ProtobufPrivacy.bundle/PrivacyInfo.xcprivacy'),
    }
    for relative, (canonical, host) in mapping.items():
        paths = [framework / relative, materials / canonical, app / host]
        require(all(path.is_file() and not path.is_symlink() and path.stat().st_size <= 1024 * 1024
                    for path in paths), 'SOURCE_FRAMEWORK_PRIVACY_RESOURCE_MISSING')
        require(paths[0].read_bytes() == paths[1].read_bytes() == paths[2].read_bytes(),
                'SOURCE_FRAMEWORK_PRIVACY_RESOURCE_MISMATCH')
    return set(mapping)


def safe_receipt(root, package, generated):
    receipt_path = package / 'SOURCE_RUNTIME.json'
    receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
    require(receipt.get('source_sha') == SOURCE_SHA and receipt.get('status') == 'PASS_SOURCE_BUILD_AND_C_API_LINK',
            'SOURCE_RUNTIME_BUILD_RECEIPT_REQUIRED')
    slices = receipt.get('slices', [])
    require(len(slices) == 2, 'SOURCE_RUNTIME_TWO_SLICES_REQUIRED')
    for row in slices:
        require(row.get('cache', {}).get('onnxruntime_USE_FULL_PROTOBUF') == 'OFF', 'SOURCE_PROTOBUF_LITE_REQUIRED')
        postpatch = row.get('postpatch_protobuf', {})
        require(postpatch.get('postpatch_header_sha256') ==
                '8b7f70ff6725e2c79f42d4970cc84911ac47ccb42f0acbdf2b7780e6ba1a016b'
                and postpatch.get('mach_absolute_time_in_header') is False, 'SOURCE_PROTOBUF_PATCH_REQUIRED')
    return {**generated, 'runtime_origin': 'SOURCE_BUILD', 'ort_source_sha': SOURCE_SHA,
            'source_runtime_receipt_sha256': hashlib.sha256(receipt_path.read_bytes()).hexdigest(),
            'slice_binary_sha256': {row['platform']: row['binary_sha256'] for row in slices},
            'source_runtime_preparation': 'VERIFIED_PACKAGE_CONTENTS',
            'sdk_source_signature': 'CHECKED_SEPARATELY_AFTER_PREPARATION',
            'native_regression': 'NOT_RUN_BY_THIS_BRIDGE',
            'app_review': 'NOT_SUBMITTED', 'apple_account_mutation': False}


def verify(root):
    generated = source_contract(root, os.environ.get('EBOOK_TESTED_SHA', ''), True)
    # Execute the exact pinned reader's verifier; source contract has already
    # proved all code clean, allowing only its exact deterministic project output.
    verifier = runpy.run_path(str(root / 'tools/suxin/scripts/inspect_runtime.py'))
    actual = verifier['inspect_source_package'](root / PACKAGE)
    require(actual.get('runtime_origin') == 'SOURCE_BUILD', 'SOURCE_RUNTIME_ORIGIN_REQUIRED')
    return safe_receipt(root, root / PACKAGE, generated)


def prepare(root):
    source_contract(root, os.environ.get('EBOOK_TESTED_SHA', ''))
    temporary = Path(os.environ['RUNNER_TEMP']).resolve(strict=True)
    work = Path(tempfile.mkdtemp(prefix='ebook-source-sdk-', dir=temporary))
    subprocess.run([sys.executable, 'tools/suxin/scripts/build_source_runtime.py',
                    '--work-dir', str(work), '--output-dir', str(root / PACKAGE),
                    '--privacy-dir', 'tools/suxin/privacy/source', '--source-repository',
                    'https://github.com/csukuangfj/onnxruntime.git', '--parallel', '3'], cwd=root, check=True)
    subprocess.run([sys.executable, 'tools/suxin/scripts/prepare_resources.py'], cwd=root, check=True)
    subprocess.run([sys.executable, 'tools/suxin/scripts/inspect_runtime.py',
                    '--source-package', str(PACKAGE)], cwd=root, check=True)
    subprocess.run([sys.executable, 'scripts/generate_xcode_project.py', '--source-runtime'], cwd=root, check=True)
    return verify(root)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=['guard', 'prepare', 'verify'])
    args = parser.parse_args()
    source_mode(os.environ.get('EBOOK_PUBLIC_OPERATION', ''), os.environ.get('EBOOK_SOURCE_RUNTIME', 'false'),
                os.environ.get('EBOOK_SDK_EXPECTED_CERT_SHA1', ''))
    if args.operation == 'guard':
        print('EBOOK_SOURCE_RUNTIME_OPERATION_GUARD_PASS')
        return
    require(os.environ.get('EBOOK_SOURCE_RUNTIME') == 'true', 'SOURCE_RUNTIME_OPT_IN_REQUIRED')
    root = Path.cwd()
    report = prepare(root) if args.operation == 'prepare' else verify(root)
    evidence = root / 'build/owner-release'
    evidence.mkdir(parents=True, exist_ok=True)
    (evidence / 'source-runtime-prepared.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n',
                                                        encoding='utf-8', newline='\n')
    print('EBOOK_SOURCE_RUNTIME_PREPARED ' + json.dumps(report, sort_keys=True))


if __name__ == '__main__':
    try:
        main()
    except ContractError as error:
        print('EBOOK_SOURCE_RUNTIME_BLOCKED ' + str(error))
        raise SystemExit(2)
    except Exception:
        print('EBOOK_SOURCE_RUNTIME_BLOCKED PRIVATE_DETAIL_SUPPRESSED')
        raise SystemExit(2)
