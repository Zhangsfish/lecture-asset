"""Synthetic contracts only: no real certificates, keys, signing or Apple calls."""
import base64
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path, PurePosixPath
import plistlib
import tempfile
import unittest
from unittest.mock import patch

import ebook_sign_source_sdk as sdk


class SDKSigningTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.package = Path(self.temp.name) / 'source-runtime'
        self.package.mkdir()
        self.outputs = []
        materials = {'ORT-LICENSE.txt': b'synthetic license', 'ORT-ThirdPartyNotices.txt': b'synthetic notices'}
        self.addCleanup(patch.stopall)
        patch.object(sdk, 'SOURCE_MATERIALS', {name: hashlib.sha256(data).hexdigest()
                                             for name, data in materials.items()}).start()
        patch.object(sdk, 'DEPS_SHA', hashlib.sha256(b'synthetic deps').hexdigest()).start()
        for name, data in {**materials, 'ORT-deps.txt': b'synthetic deps'}.items():
            self.put(name, data)
        libraries, slices = [], []
        for identifier, platform, variant in [('ios-arm64', 'iphoneos', None),
                                               ('ios-arm64-simulator', 'iphonesimulator', 'simulator')]:
            relative = f'onnxruntime.xcframework/{identifier}/onnxruntime.framework/onnxruntime'
            data = b'!<arch>\nsynthetic parser fixture, never executable'
            self.put(relative, data)
            row = {'LibraryIdentifier': identifier, 'LibraryPath': 'onnxruntime.framework',
                   'SupportedPlatform': 'ios', 'SupportedArchitectures': ['arm64']}
            if variant:
                row['SupportedPlatformVariant'] = variant
            libraries.append(row)
            slices.append({'platform': platform, 'architecture': 'arm64', 'binary_bytes': len(data),
                           'binary_sha256': hashlib.sha256(data).hexdigest()})
        self.put('onnxruntime.xcframework/Info.plist', plistlib.dumps({'AvailableLibraries': libraries}))
        self.receipt = {'schema': 'ebook-source-runtime-v1', 'status': 'PASS_SOURCE_BUILD_AND_C_API_LINK',
                        'source_sha': sdk.SOURCE_SHA, 'deps_sha256': sdk.DEPS_SHA, 'runtime_version': '1.28.2',
                        'configuration': 'Release', 'execution_provider': 'CPU', 'minimal_build': False,
                        'telemetry_requested': False, 'source_repository': 'https://github.com/csukuangfj/onnxruntime.git',
                        'output_files': self.outputs, 'slices': slices}
        self.save()
        self.env = {'EBOOK_SDK_EXPECTED_TEAM_ID': 'SYNTHETIC1', 'EBOOK_SDK_EXPECTED_CERT_SHA1': 'A' * 40,
                    'EBOOK_SDK_P12_BASE64': base64.b64encode(b'NOT_A_REAL_PKCS12').decode(),
                    'EBOOK_SDK_P12_PASSWORD': 'SYNTHETIC_ONLY_NOT_A_CREDENTIAL'}

    def put(self, name, data):
        path = self.package / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        self.outputs.append({'path': name, 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()})

    def save(self):
        (self.package / 'SOURCE_RUNTIME.json').write_text(json.dumps(self.receipt), encoding='utf-8')

    def test_actual_payload_matches_original_receipt(self):
        result = sdk.verify_package(self.package)
        self.assertEqual(len(result['binaries']), 2)
        self.assertEqual(result['source_sha'], sdk.SOURCE_SHA)

    def test_changed_payload_cannot_be_signed(self):
        (self.package / self.outputs[3]['path']).write_bytes(b'changed')
        with self.assertRaisesRegex(sdk.SigningError, 'OUTPUT_HASH'):
            sdk.verify_package(self.package)

    def test_wrong_source_and_telemetry_rejected(self):
        for field, value in [('source_sha', 'b' * 40), ('telemetry_requested', True)]:
            original = self.receipt[field]
            self.receipt[field] = value; self.save()
            with self.assertRaisesRegex(sdk.SigningError, 'PINNED_SOURCE_RECEIPT'):
                sdk.verify_package(self.package)
            self.receipt[field] = original

    def test_unlisted_payload_rejected_even_after_signing(self):
        (self.package / 'injected').write_bytes(b'no')
        with self.assertRaisesRegex(sdk.SigningError, 'UNEXPECTED_PACKAGE_FILE'):
            sdk.verify_package(self.package, signed=True)

    def test_malicious_relative_path_rejected(self):
        self.outputs[0]['path'] = '../outside'; self.save()
        with self.assertRaisesRegex(sdk.SigningError, 'PACKAGE_PATH'):
            sdk.verify_package(self.package)

    def test_sign_failure_still_deletes_isolated_keychain(self):
        calls = []
        original = ['/Users/SYNTHETIC/login.keychain-db']
        search_list = original.copy()
        def fake_run(args, code, **_kwargs):
            calls.append((args, code))
            if 'list-keychains' in args:
                if '-s' in args:
                    search_list[:] = args[args.index('-s') + 1:]
                    return b''
                return ' '.join(json.dumps(p) for p in search_list).encode()
            if code == 'PKCS12_DECRYPT_OR_FORMAT':
                return b'MAC: synthetic\nShrouded Keybag: synthetic\n'
            if code == 'IDENTITY_READBACK':
                return b'  1) ' + b'A' * 40 + b' "synthetic identity"\n'
            if code == 'SDK_CODESIGN':
                raise sdk.SigningError('SYNTHETIC_SIGN_FAILURE')
            return b''
        with patch.object(sdk.platform, 'system', return_value='Darwin'), patch.object(sdk, 'run', fake_run):
            with self.assertRaisesRegex(sdk.SigningError, 'SYNTHETIC_SIGN_FAILURE'):
                sdk.sign(self.package, self.env)
        self.assertEqual(calls[-1][1], 'KEYCHAIN_CLEANUP')
        self.assertEqual(search_list, original)
        self.assertFalse(any('default-keychain' in args for args, _ in calls))
        self.assertLess(next(i for i, (_, code) in enumerate(calls) if code == 'SDK_SEARCH_LIST_RECHECK'), len(calls) - 1)
        command = next(args for args, code in calls if code == 'SDK_CODESIGN')
        self.assertIn('--timestamp', command)
        self.assertNotIn('--keychain', command)
        self.assertNotIn('--deep', command)

    def test_verify_only_requires_no_secret_or_import(self):
        env = {k: v for k, v in self.env.items() if k not in sdk.SECRET_ENV}
        with patch.object(sdk.platform, 'system', return_value='Darwin'), \
                patch.object(sdk, 'verify_signed', return_value={'schema': 'synthetic'}) as verify, \
                patch.object(sdk, 'credentials', side_effect=AssertionError('private credentials read')):
            result = sdk.verify_only(self.package, env)
        verify.assert_called_once()
        self.assertEqual(result['private_key_material'], 'NOT_USED')

    def test_actual_leaf_must_match_public_identity_pin(self):
        sealed = self.package / 'onnxruntime.xcframework/_CodeSignature/CodeResources'
        sealed.parent.mkdir(); sealed.write_bytes(b'synthetic seal')
        def fake_run(_args, code, **kwargs):
            if code == 'ACTUAL_SLICE_ARCH':
                return b'arm64\n'
            if code == 'SDK_SIGNATURE_READBACK':
                return b'TeamIdentifier=SYNTHETIC1\nTimestamp=synthetic\n'
            if code == 'SDK_SIGNER_CERTIFICATE':
                (kwargs['cwd'] / 'codesign0').write_bytes(b'NOT_A_REAL_CERTIFICATE')
            return b''
        with tempfile.TemporaryDirectory() as directory, patch.object(sdk, 'run', fake_run):
            with self.assertRaisesRegex(sdk.SigningError, 'SDK_SIGNER_FINGERPRINT_MISMATCH'):
                sdk.verify_signed(self.package, 'SYNTHETIC1', 'A' * 40, Path(directory))

    def test_synthetic_sign_and_verify_report_only_public_evidence(self):
        leaf_bytes = b'NOT_A_REAL_CERTIFICATE'
        identity = hashlib.sha1(leaf_bytes).hexdigest().upper()
        env = {**self.env, 'EBOOK_SDK_EXPECTED_CERT_SHA1': identity}
        calls = []
        original = ['/Users/SYNTHETIC/login.keychain-db']
        search_list = original.copy()
        def fake_run(args, code, **kwargs):
            calls.append(code)
            if 'list-keychains' in args:
                if '-s' in args:
                    search_list[:] = args[args.index('-s') + 1:]
                    return b''
                return ' '.join(json.dumps(p) for p in search_list).encode()
            if code == 'PKCS12_DECRYPT_OR_FORMAT':
                return b'MAC: synthetic\nShrouded Keybag: synthetic\n'
            if code == 'IDENTITY_READBACK':
                return b'  1) ' + identity.encode() + b' "synthetic identity"\n'
            if code == 'SDK_CODESIGN':
                sealed = self.package / 'onnxruntime.xcframework/_CodeSignature/CodeResources'
                sealed.parent.mkdir(); sealed.write_bytes(b'synthetic seal')
            if code == 'ACTUAL_SLICE_ARCH':
                return b'arm64\n'
            if code == 'SDK_SIGNATURE_READBACK':
                return b'TeamIdentifier=SYNTHETIC1\nTimestamp=synthetic\n'
            if code == 'SDK_SIGNER_CERTIFICATE':
                (kwargs['cwd'] / 'codesign0').write_bytes(leaf_bytes)
            return b''
        with patch.object(sdk.platform, 'system', return_value='Darwin'), patch.object(sdk, 'run', fake_run):
            result = sdk.sign(self.package, env)
            public_only = {k: v for k, v in env.items() if k not in sdk.SECRET_ENV}
            verified = sdk.verify_only(self.package, public_only)
        self.assertEqual(result['status'], 'PASS_SIGNED_SOURCE_SDK')
        self.assertEqual(verified['signer_certificate_sha256'], hashlib.sha256(leaf_bytes).hexdigest())
        self.assertEqual(result['source_receipt_sha256'], verified['source_receipt_sha256'])
        self.assertEqual(result['temporary_keychain_cleanup'], 'VERIFIED_REMOVED')
        self.assertEqual(result['identity_lookup'], 'EXACT_SHA1_VIA_TEMPORARY_SEARCH_LIST')
        self.assertTrue(result['search_list_context']['temporary_keychain_registered'])
        self.assertTrue(result['search_list_context']['original_search_list_restored'])
        self.assertEqual(search_list, original)
        self.assertEqual(calls.count('KEYCHAIN_IMPORT'), 1)
        serialized = json.dumps(result)
        self.assertNotIn(env['EBOOK_SDK_P12_PASSWORD'], serialized)
        self.assertNotIn(env['EBOOK_SDK_P12_BASE64'], serialized)
        self.assertNotIn(identity, serialized)
        self.assertNotIn(str(self.package), serialized)

    def test_children_do_not_inherit_private_environment_or_log_output(self):
        import subprocess
        result = subprocess.CompletedProcess([], 0, stdout=b'public', stderr=b'')
        with patch.dict(sdk.os.environ, {**self.env, 'UNRELATED_ASC_CREDENTIAL': 'SYNTHETIC_PRIVATE'}), \
                patch.object(sdk.subprocess, 'run', return_value=result) as child:
            self.assertEqual(sdk.run(['/usr/bin/codesign', '--version'], 'SYNTHETIC'), b'public')
        environment = child.call_args.kwargs['env']
        self.assertFalse(any(k in environment for k in (*sdk.SECRET_ENV, 'UNRELATED_ASC_CREDENTIAL')))
        self.assertNotIn('shell', child.call_args.kwargs)

    def test_codesign_classification_never_returns_names_paths_or_secret_args(self):
        raw = b'/Users/SYNTHETIC_LEGAL_NAME/private.xcframework: errSecInternalComponent\nSYNTHETIC_PASSWORD AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        result = sdk.signing_failure(raw, 1)
        self.assertEqual(result['matches'][0]['category'], 'PRIVATE_KEY_ACCESS_OR_TRUST_UNRESOLVED')
        public = json.dumps(result)
        for value in ['SYNTHETIC_LEGAL_NAME', '/Users/', 'SYNTHETIC_PASSWORD', 'A' * 40]:
            self.assertNotIn(value, public)
        self.assertEqual(result['matches'][0]['matched_phrase'], 'errSecInternalComponent')
        unknown = sdk.signing_failure(b'synthetic unmatched error', 2)
        self.assertEqual(unknown['matches'][0]['category'], 'UNCLASSIFIED_CODESIGN_FAILURE')

    def test_probe_search_list_is_restored_after_real_operation_error(self):
        original = ['/Users/SYNTHETIC/Library/Keychains/login.keychain-db', '/Library/Keychains/System.keychain']
        state = original.copy()
        def fake_run(args, _code, **_kwargs):
            if '-s' in args:
                state[:] = args[args.index('-s') + 1:]
                return b''
            return ('\n'.join('"' + p + '"' for p in state)).encode()
        with patch.object(sdk, 'run', fake_run):
            with self.assertRaisesRegex(sdk.SigningError, 'SYNTHETIC_OPERATION'):
                with sdk.temporary_signing_search_list(PurePosixPath('/private/tmp/SYNTHETIC.keychain-db')):
                    self.assertEqual(state[0], '/private/tmp/SYNTHETIC.keychain-db')
                    raise sdk.SigningError('SYNTHETIC_OPERATION')
        self.assertEqual(state, original)

    def test_probe_only_retries_keychain_failure_once_and_labels_sample(self):
        import ebook_sdk_sign_probe as probe
        sample = Path(self.temp.name) / 'sample.xcframework'; sample.mkdir()
        (sample / 'synthetic-resource').write_bytes(b'not a production SDK')
        @contextmanager
        def identity(_env):
            yield 'SYNTHETIC1', 'A' * 40, Path('/private/tmp/SYNTHETIC.keychain-db'), Path(self.temp.name)
        @contextmanager
        def search(_keychain):
            yield
        calls = []
        def attempt(*args):
            calls.append(args)
            if len(calls) == 1:
                raise sdk.SigningError('SDK_CODESIGN', sdk.signing_failure(b'errSecInternalComponent', 1))
        with patch.object(sdk.platform, 'system', return_value='Darwin'), \
                patch.object(probe, 'build_sample', return_value=(sample, {'native_build': 'SYNTHETIC_NOT_EXECUTED'})), \
                patch.object(sdk, 'isolated_signing_identity', identity), patch.object(sdk, 'temporary_signing_search_list', search), \
                patch.object(sdk, 'sign_framework', attempt), patch.object(sdk, 'verify_framework_signature', return_value={}):
            result = sdk.probe_only(self.env)
        self.assertEqual(len(calls), 2)
        self.assertIsNotNone(calls[0][2])
        self.assertIsNone(calls[1][2])
        self.assertEqual([a['status'] for a in result['attempts']], ['FAIL', 'PASS'])
        self.assertEqual(result['scope'], 'DIAGNOSTIC_SAMPLE')
        self.assertEqual(result['production_sdk_signature'], 'NOT_TESTED')

    def test_probe_accepts_canonical_keychain_alias_and_restores_original_order(self):
        original = ['/var/SYNTHETIC/login.keychain-db', '/Library/Keychains/System.keychain']
        state = original.copy()
        commands = []
        def canonical(path):
            return '/private' + path if path.startswith('/var/') else path
        def fake_run(args, _code, **_kwargs):
            commands.append(args)
            if '-s' in args:
                state[:] = [canonical(p) for p in args[args.index('-s') + 1:]]
                return b''
            return ('\n'.join('"' + p + '"' for p in state)).encode()
        with patch.object(sdk, 'run', fake_run), patch.object(sdk.os.path, 'realpath', side_effect=canonical):
            with sdk.temporary_signing_search_list(PurePosixPath('/var/SYNTHETIC/temp.keychain-db')) as evidence:
                self.assertTrue(evidence['temporary_keychain_registered'])
                self.assertTrue(evidence['requested_canonical_list_matches'])
            self.assertTrue(evidence['original_search_list_restored'])
        restore = [args for args in commands if '-s' in args][-1]
        self.assertEqual(restore[restore.index('-s') + 1:], original)
        self.assertNotIn('/var/', json.dumps(evidence))

    def test_search_list_signing_command_omits_explicit_keychain_only_when_requested(self):
        with patch.object(sdk, 'run', return_value=b'') as operation:
            sdk.sign_framework(Path('DIAGNOSTIC.xcframework'), 'A' * 40, None)
            diagnostic = operation.call_args.args[0]
            sdk.sign_framework(Path('CONTROL.xcframework'), 'A' * 40, Path('ISOLATED.keychain-db'))
            explicit_control = operation.call_args.args[0]
        self.assertEqual(diagnostic[:4], ['/usr/bin/codesign', '--timestamp', '--sign', 'A' * 40])
        self.assertNotIn('--keychain', diagnostic)
        self.assertIn('--keychain', explicit_control)

    def test_probe_does_not_retry_bundle_failure_as_keychain_problem(self):
        import ebook_sdk_sign_probe as probe
        sample = Path(self.temp.name) / 'sample.xcframework'; sample.mkdir()
        @contextmanager
        def identity(_env):
            yield 'SYNTHETIC1', 'A' * 40, Path('/private/tmp/SYNTHETIC.keychain-db'), Path(self.temp.name)
        failure = sdk.SigningError('SDK_CODESIGN', sdk.signing_failure(b'bundle format unrecognized', 1))
        with patch.object(sdk.platform, 'system', return_value='Darwin'), \
                patch.object(probe, 'build_sample', return_value=(sample, {})), \
                patch.object(sdk, 'isolated_signing_identity', identity), \
                patch.object(sdk, 'sign_framework', side_effect=failure) as signing:
            with self.assertRaises(sdk.SigningError):
                sdk.probe_only(self.env)
        self.assertEqual(signing.call_count, 1)
        self.assertEqual(len(failure.diagnostic['diagnostic_attempts']), 1)


if __name__ == '__main__':
    unittest.main()
