"""Synthetic safety contracts only; never signing/upload/device evidence."""
import ast
import copy
import datetime as dt
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ebook_public_contract as public
import ebook_source_runtime_prepare as source_runtime


class PublicReleaseTests(unittest.TestCase):
    def setUp(self):
        self.team = 'SYNTHETIC1'
        self.info = {'CFBundleIdentifier': public.BUNDLE,
                     'CFBundleShortVersionString': '1.1', 'CFBundleVersion': '1.1',
                     'ITSAppUsesNonExemptEncryption': False, 'MinimumOSVersion': '17.0'}
        self.entitlements = {'application-identifier': self.team + '.' + public.BUNDLE,
                             'com.apple.developer.team-identifier': self.team,
                             'get-task-allow': False}
        self.profile = {'Entitlements': copy.deepcopy(self.entitlements), 'TeamIdentifier': [self.team],
                        'ExpirationDate': dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1)}

    def test_public_export_and_metadata_reject_internal_version(self):
        options = public.export_options(self.team)
        self.assertEqual(options['destination'], 'export')
        self.assertIs(options['testFlightInternalTestingOnly'], False)
        public.metadata_contract(self.info, '1.1')
        for key, value in [('CFBundleShortVersionString', '0.1.0'), ('CFBundleShortVersionString', '1.0'),
                           ('CFBundleVersion', '2.1'),
                           ('CFBundleIdentifier', 'com.zhangsfish.lectureasset'),
                           ('ITSAppUsesNonExemptEncryption', True)]:
            invalid = {**self.info, key: value}
            with self.subTest(key=key), self.assertRaises(public.ContractError):
                public.metadata_contract(invalid, '1.1')

    def test_shared_signed_verifier_keeps_internal_default_and_public_pin(self):
        source = Path(__file__).with_name('ebook_verify_export.py').read_text(encoding='utf8')
        tree = ast.parse(source)
        function = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                        and node.name == 'exported_product_matches')
        namespace = {'os': os}
        exec(compile(ast.Module(body=[function], type_ignores=[]), '<actual-shared-version-contract>', 'exec'), namespace)
        matches = namespace['exported_product_matches']
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(matches(self.info))
            self.assertTrue(matches({**self.info, 'CFBundleShortVersionString': '0.1.0'}))
        with patch.dict(os.environ, {'EBOOK_EXPECTED_VERSION': '1.1'}):
            self.assertTrue(matches(self.info))
            self.assertFalse(matches({**self.info, 'CFBundleShortVersionString': '0.1.0'}))
            self.assertFalse(matches({**self.info, 'CFBundleIdentifier': 'wrong'}))
        self.assertIn('if not exported_product_matches(info):', source)

    def test_profile_rejects_age_debug_expired_and_device_signing(self):
        public.profile_contract(self.entitlements, self.profile, self.team)
        invalid_cases = [
            lambda e, p: e.update({public.AGE_KEY: True}),
            lambda e, p: e.update({public.AGE_KEY: False}),
            lambda e, p: e.update({'get-task-allow': True}),
            lambda e, p: p['Entitlements'].pop('get-task-allow'),
            lambda e, p: p.update({'ProvisionedDevices': ['SYNTHETIC']}),
            lambda e, p: p.update({'ProvisionsAllDevices': True}),
            lambda e, p: p.update({'ExpirationDate': dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)}),
            lambda e, p: p.update({'TeamIdentifier': ['WRONGTEAM1']}),
            lambda e, p: e.update({'application-identifier': 'wrong'}),
        ]
        for index, mutation in enumerate(invalid_cases):
            ent, profile = copy.deepcopy(self.entitlements), copy.deepcopy(self.profile)
            mutation(ent, profile)
            with self.subTest(case=index), self.assertRaises(public.ContractError):
                public.profile_contract(ent, profile, self.team)
        # An unused profile allowance never becomes a claimed App entitlement.
        profile = copy.deepcopy(self.profile)
        profile['Entitlements'][public.AGE_KEY] = True
        public.profile_contract(self.entitlements, profile, self.team)

    def test_same_ipa_guard_rejects_changed_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            ipa = Path(folder) / 'synthetic.ipa'
            ipa.write_bytes(b'first signed bytes')
            manifest = {'ipa_sha256': hashlib.sha256(ipa.read_bytes()).hexdigest(),
                        'ipa_bytes': ipa.stat().st_size}
            public.verify_digest(ipa, manifest)
            ipa.write_bytes(b'other signed bytes')
            with self.assertRaises(public.ContractError):
                public.verify_digest(ipa, manifest)
            (Path(folder) / 'second.ipa').write_bytes(b'other')
            with self.assertRaises(public.ContractError):
                public.single_ipa(folder)

    def test_source_rejects_moving_ref_before_git_or_credentials(self):
        for value in ('main', 'codex/release', 'a' * 39, 'a' * 40 + '; echo secret'):
            with self.subTest(value=value), self.assertRaises(public.ContractError), \
                    patch.object(public, 'capture', side_effect=AssertionError('must not reach git')):
                public.source_contract(Path.cwd(), value)
        env = {**os.environ, 'EBOOK_TESTED_SHA': 'main'}
        result = subprocess.run([sys.executable, str(Path(public.__file__)), 'source'],
                                env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout.strip(), 'EBOOK_PUBLIC_CONTRACT_FAILED FULL_READER_SHA_REQUIRED')

    def test_existing_manual_entry_isolates_public_routes_and_preserves_internal_job(self):
        root = Path(__file__).resolve().parents[1]
        routed = (root / '.github/workflows/s00-testflight.yml').read_text(encoding='utf8')
        standalone = (root / '.github/workflows/ebook-public-release.yml').read_text(encoding='utf8')
        internal, public_job = routed.split('jobs:\n', 1)[1].split('  public-release:\n', 1)
        public_job, owner_job = public_job.split('  owner-group:\n', 1)
        owner_job = owner_job.split('  certificate-issue:\n', 1)[0]
        internal = internal.replace(
            "    if: github.event.repository.private == false && !startsWith(inputs.operation, 'public-')\n",
            '    if: github.event.repository.private == false\n', 1)
        # This digest is the exact original job at c7065abb, including pinned
        # reader, every step, internal credential scope and all internal tests.
        self.assertEqual(hashlib.sha256(internal.encode()).hexdigest(),
                         '78fd0de9f3e3f3c25b49ac60c15714a5944481090c29a16050f7b2d33b4a07ae')
        public_job = '  public-release:\n' + public_job
        normalized = public_job.replace(
            "github.event.repository.private == false && contains(fromJSON('[\"public-prepare\",\"public-upload\",\"public-status-only\"]'), inputs.operation)",
            'github.event.repository.private == false', 1).replace(
            "${{ inputs.operation == 'public-prepare' && 'prepare-only' || inputs.operation == 'public-upload' && 'upload' || 'status-only' }}",
            '${{ inputs.operation }}', 1).replace(
            "inputs.operation == 'public-prepare'", "inputs.operation == 'prepare-only'").replace(
            "inputs.operation == 'public-upload' || inputs.operation == 'public-status-only'",
            "inputs.operation == 'upload' || inputs.operation == 'status-only'").replace(
            "inputs.source_runtime && inputs.operation == 'public-upload'",
            "inputs.source_runtime && inputs.operation == 'upload'")
        self.assertEqual(normalized, standalone.split('jobs:\n', 1)[1])
        early_steps, signing_tail = public_job.split('      - name: Sign and verify the source XCFramework', 1)
        signing_step = signing_tail.split('      - name: Prepare public 1.1 archives', 1)[0]
        self.assertNotIn('secrets.', early_steps)
        self.assertEqual(signing_step.count('secrets.'), 2)
        self.assertIn('inputs.source_runtime && inputs.source_sdk_certificate_sha1', signing_step)
        self.assertIn('ci_integration.py --scope formats --source-runtime', signing_step)
        self.assertEqual(public_job.count('secrets.'), 5)
        self.assertIn('        default: prepare-only\n', routed)
        self.assertIn('public-prepare, public-upload, public-status-only, public-owner-group, public-issue-certificate, public-probe-sdk-signature]', routed)
        self.assertIn("inputs.operation == 'public-owner-group'", owner_job)
        self.assertIn('EBOOK_PUBLIC_OPERATION: owner-group', owner_job)
        self.assertNotIn('xcodebuild', owner_job)
        self.assertNotIn('prepare_resources', owner_job)
        owner_checks = owner_job.split('      - name: Verify exact Apple build and deliver to the existing internal group', 1)[0]
        self.assertNotIn('secrets.', owner_checks)

    def test_source_runtime_upload_requires_explicit_signing_and_guard_precedes_credentials(self):
        for operation in ('prepare-only', 'upload', 'status-only', 'owner-group'):
            source_runtime.source_mode(operation, 'false', '')
        source_runtime.source_mode('prepare-only', 'true', '')
        source_runtime.source_mode('upload', 'true', 'a' * 40)
        for operation in ('upload', 'status-only', 'owner-group'):
            with self.subTest(operation=operation), self.assertRaises(public.ContractError):
                source_runtime.source_mode(operation, 'true', '')
        with self.assertRaises(public.ContractError):
            source_runtime.source_mode('prepare-only', 'yes', '')
        with self.assertRaises(public.ContractError):
            source_runtime.source_mode('upload', 'true', 'wrong-fingerprint')
        result = subprocess.run([sys.executable, str(Path(source_runtime.__file__)), 'guard'],
                                env={**os.environ, 'EBOOK_PUBLIC_OPERATION': 'upload', 'EBOOK_SOURCE_RUNTIME': 'true',
                                     'EBOOK_SDK_EXPECTED_CERT_SHA1': ''},
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn('SOURCE_RUNTIME_UPLOAD_REQUIRES_SDK_SIGNATURE', result.stdout)
        root = Path(__file__).resolve().parents[1]
        shell = (root / 'scripts/ebook_public_release.sh').read_text(encoding='utf8')
        self.assertLess(shell.index('ebook_source_runtime_prepare.py" guard'), shell.index('key_file='))
        self.assertLess(shell.index('ebook_sign_source_sdk.py" --verify-only'), shell.index('key_file='))
        for path in ['s00-testflight.yml', 'ebook-public-release.yml']:
            workflow = (root / '.github/workflows' / path).read_text(encoding='utf8')
            self.assertIn('      source_runtime:\n', workflow)
            self.assertIn('        default: false\n', workflow)
            self.assertLess(workflow.index('ebook_source_runtime_prepare.py guard'),
                            workflow.index('      - name: Owner-authorized public build upload'))

    def generated_fixture(self, root):
        paths = {'eBOOK.xcodeproj/project.pbxproj': 'controlled source project\n',
                 'eBOOK.xcodeproj/xcshareddata/xcschemes/eBOOK.xcscheme': 'controlled scheme\n'}
        generator = root / 'scripts/generate_xcode_project.py'
        generator.parent.mkdir(parents=True)
        generator.write_text('def generate(source_runtime=False):\n    assert source_runtime\n    return '
                             + repr(paths) + '\n', encoding='utf8')
        for path, contents in paths.items():
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(contents.encode())
        return paths

    def test_source_generated_contract_accepts_only_exact_generator_outputs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            expected = self.generated_fixture(root)
            status = b' M eBOOK.xcodeproj/project.pbxproj\0'
            result = public.generated_project_contract(root, status)
            self.assertIs(result['controlled_generated_project_only'], True)
            self.assertEqual(set(result['generated_file_sha256']), set(expected))
            (root / 'eBOOK.xcodeproj/project.pbxproj').write_text('manual modification', encoding='utf8')
            with self.assertRaisesRegex(public.ContractError, 'SOURCE_GENERATED_CONTENT_MISMATCH'):
                public.generated_project_contract(root, status)

    def test_source_generated_contract_rejects_source_staging_and_untracked_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.generated_fixture(root)
            base = b' M eBOOK.xcodeproj/project.pbxproj\0'
            for bad in (b' M Sources/Reader.swift\0', b'M  eBOOK.xcodeproj/project.pbxproj\0',
                        b'?? private-book.txt\0', b'R  eBOOK.xcodeproj/project.pbxproj\0old\0'):
                with self.subTest(status=bad), self.assertRaises(public.ContractError):
                    public.generated_project_contract(root, base + bad)
            with self.assertRaises(public.ContractError):
                public.generated_project_contract(root, b'')

    def test_source_framework_removal_requires_identical_explicit_host_resources(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            app = root / 'App'
            framework = app / 'Frameworks/onnxruntime.framework'
            paths = {'PrivacyInfo.xcprivacy': 'ONNXRuntimePrivacy.bundle/PrivacyInfo.xcprivacy',
                     'ProtobufPrivacy.bundle/Info.plist': 'ProtobufPrivacy.bundle/Info.plist',
                     'ProtobufPrivacy.bundle/PrivacyInfo.xcprivacy': 'ProtobufPrivacy.bundle/PrivacyInfo.xcprivacy'}
            for relative, host in paths.items():
                for target in [framework / relative, app / host, root / 'tools/suxin/privacy/source' / host]:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(('original synthetic ' + host).encode())
            self.assertEqual(source_runtime.source_framework_resources(root, app, framework), set(paths))
            (app / 'ProtobufPrivacy.bundle/PrivacyInfo.xcprivacy').write_bytes(b'changed host declaration')
            with self.assertRaisesRegex(public.ContractError, 'SOURCE_FRAMEWORK_PRIVACY_RESOURCE_MISMATCH'):
                source_runtime.source_framework_resources(root, app, framework)


if __name__ == '__main__':
    unittest.main(verbosity=2)
