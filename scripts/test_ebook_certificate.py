"""Offline public-CSR/API contracts. No Apple account or owner identity is used."""
import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import ebook_issue_certificate as cert


class CertificateContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Original ephemeral self-signed test material, deleted after this suite.
        # These keys are never submitted to Apple, retained, printed or uploaded.
        cls.directory = tempfile.TemporaryDirectory(prefix='ebook-public-csr-contract-')
        root = Path(cls.directory.name)
        executable = shutil.which('openssl')
        if executable is None:
            raise RuntimeError('Existing OpenSSL required; no installation is performed')
        cls.material = []
        config = root / 'original-synthetic.cnf'
        config.write_text('[req]\ndistinguished_name=dn\nprompt=no\n[dn]\nCN=Original Synthetic Contract\n',
                          encoding='ascii')
        for number in (1, 2):
            key = root / f'synthetic-{number}.key'
            request = root / f'synthetic-{number}.csr'
            pem = root / f'synthetic-{number}.pem'
            for command in [
                ['genpkey', '-algorithm', 'RSA', '-pkeyopt', 'rsa_keygen_bits:2048', '-out', str(key)],
                ['req', '-new', '-config', str(config), '-key', str(key),
                 '-subj', '/CN=Original Synthetic Contract', '-out', str(request)],
                ['x509', '-req', '-in', str(request), '-signkey', str(key), '-days', '1', '-out', str(pem)],
            ]:
                result = subprocess.run([executable, *command], capture_output=True, timeout=30)
                if result.returncode:
                    raise RuntimeError('Synthetic crypto fixture failed; output suppressed')
            key.chmod(0o600)
            csr = cert.openssl(['req', '-outform', 'DER'], request.read_bytes())
            der = cert.openssl(['x509', '-outform', 'DER'], pem.read_bytes())
            cls.material.append((csr, der))

    @classmethod
    def tearDownClass(cls):
        cls.directory.cleanup()

    def event(self, der=None):
        der = self.material[0][0] if der is None else der
        return {'inputs': {'operation': 'public-issue-certificate',
                           'certificate_csr_der_base64': base64.b64encode(der).decode()}}

    def row(self, number=0, identifier='SYNTHETIC1'):
        return {'type': 'certificates', 'id': identifier,
                'attributes': {'certificateType': 'DISTRIBUTION',
                               'certificateContent': base64.b64encode(self.material[number][1]).decode()}}

    def response(self, rows):
        return {'http_status': 200, 'body': {'data': rows, 'links': {'next': None}}}

    def test_public_der_csr_signature_and_matching_spki(self):
        der, spki, pem = cert.read_csr(self.event())
        self.assertEqual(der, self.material[0][0])
        self.assertTrue(pem.startswith('-----BEGIN CERTIFICATE REQUEST-----\n'))
        self.assertEqual(spki, cert.certificate(self.row())[2])
        # Flip bytes inside the RSA signature while preserving ASN.1 structure.
        for distance in (1, 17):
            altered = bytearray(der)
            altered[-distance] ^= 1
            with self.subTest(signature_byte=distance), self.assertRaises(cert.CertificateError):
                cert.read_csr(self.event(bytes(altered)))
        with self.assertRaises(cert.CertificateError):
            cert.read_csr(self.event(der + b'trailing'))

    def test_csr_verify_success_accepts_each_real_output_channel(self):
        for channel in range(3):
            values = [b'', b'', b'']
            values[channel] = b'verify OK\r\n'
            cert.verify_csr_result(0, *values)
        cert.verify_csr_result(0, b'', b'Certificate request self-signature verify OK\n', b'')

    def test_csr_verify_failure_text_rejects_zero_exit_and_mixed_success(self):
        for channel in range(3):
            values = [b'', b'', b'']
            values[channel] = b'verify failure\n'
            with self.subTest(channel=channel), self.assertRaises(cert.CertificateError):
                cert.verify_csr_result(0, *values)
        for values in [(b'verify OK\n', b'verify failure\n', b''), (b'', b'', b''),
                       (b'unverified text\n', b'', b'')]:
            with self.assertRaises(cert.CertificateError):
                cert.verify_csr_result(0, *values)
        with self.assertRaises(cert.CertificateError):
            cert.verify_csr_result(1, b'verify OK\n', b'', b'')

    def test_explicit_operation_and_strict_base64_are_required(self):
        event = self.event()
        event['inputs']['operation'] = 'upload'
        with self.assertRaises(cert.CertificateError):
            cert.read_csr(event)
        event = self.event()
        event['inputs']['certificate_csr_der_base64'] += '\n'
        with self.assertRaises(cert.CertificateError):
            cert.read_csr(event)

    def test_unrelated_certificates_do_not_block_one_issue(self):
        _, spki, pem = cert.read_csr(self.event())
        actions = []
        def api(action, payload):
            actions.append(action)
            if action == 'list':
                return self.response([self.row(1, 'OTHERTEAM1')])
            self.assertEqual(action, 'issue')
            self.assertEqual(payload['data']['attributes']['certificateType'], 'DISTRIBUTION')
            return {'http_status': 201, 'body': {'data': self.row()}}
        receipt = {'post_attempted': False}
        result = cert.issue_or_reuse(api, spki, pem, receipt)
        self.assertEqual(result[1], self.material[0][1])
        self.assertEqual(actions, ['list', 'issue'])
        self.assertTrue(receipt['post_attempted'])

    def test_unique_existing_spki_is_reused_without_post(self):
        _, spki, pem = cert.read_csr(self.event())
        actions = []
        def api(action, payload):
            actions.append(action)
            return self.response([self.row(), self.row(1, 'OTHERTEAM1')])
        receipt = {'post_attempted': False}
        cert.issue_or_reuse(api, spki, pem, receipt)
        self.assertEqual(actions, ['list'])
        self.assertFalse(receipt['post_attempted'])
        self.assertEqual(receipt['issuance_action'], 'REUSED_EXISTING_MATCHING_SPKI')

    def test_duplicate_matching_spki_and_pagination_fail_closed(self):
        _, spki, pem = cert.read_csr(self.event())
        for response in [self.response([self.row(), self.row(identifier='DUPLICATE1')]),
                         {'http_status': 200, 'body': {'data': [], 'links': {'next': 'unread'}}}]:
            with self.assertRaises(cert.CertificateError):
                cert.issue_or_reuse(lambda action, payload: response, spki, pem, {})

    def test_uncertain_post_reconciles_by_get_without_retry_or_revoke(self):
        _, spki, pem = cert.read_csr(self.event())
        actions = []
        def api(action, payload):
            actions.append(action)
            if action == 'issue':
                return {'http_status': 0, 'transport_error': 'NETWORK_OR_TIMEOUT'}
            return self.response([] if len(actions) == 1 else [self.row()])
        receipt = {}
        cert.issue_or_reuse(api, spki, pem, receipt)
        self.assertEqual(actions, ['list', 'issue', 'list'])
        self.assertEqual(receipt['issuance_action'], 'RECONCILED_MATCHING_SPKI_AFTER_POST')

    def test_apple_quota_and_role_errors_are_preserved_without_revoke(self):
        _, spki, pem = cert.read_csr(self.event())
        for status, code in [(403, 'FORBIDDEN_ERROR'), (409, 'STATE_ERROR.ENTITY_ERROR')]:
            actions = []
            def api(action, payload):
                actions.append(action)
                return (self.response([]) if action == 'list' else
                        {'http_status': status, 'body': {'errors': [{'code': code, 'detail': 'private suppressed'}]}})
            receipt = {}
            with self.assertRaises(cert.CertificateError):
                cert.issue_or_reuse(api, spki, pem, receipt)
            self.assertEqual(receipt['apple_http_status'], status)
            self.assertEqual(receipt['apple_error_codes'], [code])
            self.assertEqual(actions.count('issue'), 1)
            self.assertNotIn('revoke', actions)

    def test_issued_other_key_is_rejected(self):
        _, spki, pem = cert.read_csr(self.event())
        def api(action, payload):
            return self.response([]) if action == 'list' else {'http_status': 201, 'body': {'data': self.row(1)}}
        with self.assertRaisesRegex(cert.CertificateError, 'ISSUED_CERTIFICATE_SPKI_MISMATCH'):
            cert.issue_or_reuse(api, spki, pem, {})

    def test_validate_only_cli_has_no_apple_call_or_key_requirement(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            event = root / 'event.json'
            event.write_text(json.dumps(self.event()), encoding='utf-8')
            environment = {k: v for k, v in os.environ.items() if not k.startswith('APP_STORE_CONNECT_')}
            result = subprocess.run([sys.executable, cert.__file__, '--validate-only', '--event-file', str(event),
                                     '--output-dir', str(root / 'public')], env=environment,
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout)
            status = json.loads((root / 'public/STATUS.json').read_text())
            self.assertEqual(status['status'], 'PUBLIC_CSR_VALIDATED_NO_APPLE_CALL')
            self.assertFalse(status['post_attempted'])
            self.assertEqual({p.name for p in (root / 'public').iterdir()}, {'STATUS.json'})
            self.assertNotIn('BEGIN', result.stdout)

    def test_registered_job_is_explicit_isolated_and_has_public_only_artifacts(self):
        root = Path(__file__).resolve().parents[1]
        text = (root / '.github/workflows/s00-testflight.yml').read_text(encoding='utf-8')
        job = text.split('\n  certificate-issue:\n', 1)[1]
        self.assertIn("inputs.operation == 'public-issue-certificate'", job)
        self.assertIn("github.ref == 'refs/heads/codex/ebook-device-installation'", job)
        early = job.split('      - name: Issue or reuse the authorized public-SPKI Distribution certificate', 1)[0]
        self.assertNotIn('secrets.', early)
        self.assertEqual(job.count('secrets.'), 3)
        self.assertNotIn('inputs.certificate_csr_der_base64', job)
        self.assertIn('bridge/build/certificate-public/distribution.cer\n', job)
        self.assertIn('bridge/build/certificate-public/STATUS.json\n', job)
        self.assertNotIn('*.p8', job)
        self.assertNotIn('xcodebuild', job)


if __name__ == '__main__':
    unittest.main(verbosity=2)
