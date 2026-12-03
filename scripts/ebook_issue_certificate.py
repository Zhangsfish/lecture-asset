"""Owner-authorized DISTRIBUTION issuance from a public DER CSR, never a key.

Only this CSR's SPKI is an idempotency boundary. Unrelated team certificates are
preserved. POST occurs at most once; uncertain responses reconcile by GET only.
The sole public outputs are distribution.cer and a bounded STATUS.json receipt.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


class CertificateError(Exception):
    pass


def require(value, code):
    if not value:
        raise CertificateError(code)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def verify_csr_result(returncode, stdout, stderr, output):
    # OpenSSL/LibreSSL versions send req -verify diagnostics to different BIOs:
    # stderr, stdout, or the requested -out file. Require explicit success and
    # reject failure text even when older versions return zero for a bad CSR.
    channels = b'\n'.join([stdout, stderr, output])
    success = re.search(rb'(?im)^\s*(?:Certificate request self-signature )?verify\s+OK\s*$', channels)
    failure = re.search(rb'\b(?:fail(?:ure|ed)?|error|invalid)\b', channels, re.I)
    require(returncode == 0 and success is not None and failure is None,
            'PUBLIC_CSR_SIGNATURE_NOT_VERIFIED')


def openssl(arguments, data=b''):
    command = shutil.which('openssl')
    require(command is not None, 'EXISTING_OPENSSL_REQUIRED')
    if arguments[0] == 'req' and '-config' not in arguments:
        arguments = [arguments[0], '-config', os.devnull, *arguments[1:]]
    # Named binary input/output avoids Windows OpenSSL stdin/text-mode changes.
    # These temporary bytes are public CSR/certificates/public keys only.
    with tempfile.TemporaryDirectory(prefix='ebook-public-crypto-') as directory:
        source, target = Path(directory) / 'input.bin', Path(directory) / 'output.bin'
        source.write_bytes(data)
        result = subprocess.run([command, *arguments, '-in', str(source), '-out', str(target)],
                                capture_output=True, timeout=30)
        require(result.returncode == 0, 'PUBLIC_CRYPTO_VALIDATION_FAILED')
        output = target.read_bytes() if target.exists() else b''
        require(len(output) <= 65536, 'PUBLIC_CRYPTO_OUTPUT_LIMIT')
        if arguments[0] == 'req' and '-verify' in arguments:
            verify_csr_result(result.returncode, result.stdout, result.stderr, output)
        return output


def read_csr(event):
    inputs = event.get('inputs', {})
    require(inputs.get('operation') == 'public-issue-certificate', 'EXPLICIT_CERTIFICATE_OPERATION_REQUIRED')
    require(inputs.get('source_runtime') not in (True, 'true'), 'UNEXPECTED_SOURCE_RUNTIME_FLAG')
    encoded = inputs.get('certificate_csr_der_base64', '')
    require(isinstance(encoded, str) and 1 <= len(encoded) <= 24000, 'PUBLIC_CSR_BASE64_REQUIRED')
    try:
        der = base64.b64decode(encoded, validate=True)
    except (ValueError, base64.binascii.Error) as error:
        raise CertificateError('PUBLIC_CSR_BASE64_INVALID') from error
    require(128 <= len(der) <= 16384 and der.startswith(b'\x30'), 'PUBLIC_DER_CSR_REQUIRED')
    openssl(['req', '-inform', 'DER', '-verify', '-noout'], der)
    canonical = openssl(['req', '-inform', 'DER', '-outform', 'DER'], der)
    require(canonical == der, 'PUBLIC_CSR_TRAILING_OR_NONCANONICAL_DATA')
    public = openssl(['req', '-inform', 'DER', '-pubkey', '-noout'], der)
    spki = openssl(['pkey', '-pubin', '-outform', 'DER'], public)
    pem = openssl(['req', '-inform', 'DER', '-outform', 'PEM'], der).decode('ascii').replace('\r\n', '\n')
    return der, spki, pem


def certificate(row):
    require(isinstance(row, dict) and row.get('type') == 'certificates', 'CERTIFICATE_RESOURCE_SHAPE')
    identifier = row.get('id')
    require(isinstance(identifier, str) and re.fullmatch(r'[A-Za-z0-9-]{1,128}', identifier), 'CERTIFICATE_ID_SHAPE')
    attributes = row.get('attributes', {})
    require(attributes.get('certificateType') == 'DISTRIBUTION', 'UNEXPECTED_CERTIFICATE_TYPE')
    try:
        der = base64.b64decode(attributes.get('certificateContent', ''), validate=True)
    except (ValueError, base64.binascii.Error) as error:
        raise CertificateError('CERTIFICATE_CONTENT_INVALID') from error
    require(128 <= len(der) <= 16384, 'CERTIFICATE_DER_SIZE')
    canonical = openssl(['x509', '-inform', 'DER', '-outform', 'DER'], der)
    require(canonical == der, 'CERTIFICATE_DER_NOT_CANONICAL')
    public = openssl(['x509', '-inform', 'DER', '-pubkey', '-noout'], der)
    spki = openssl(['pkey', '-pubin', '-outform', 'DER'], public)
    return identifier, der, spki


def success(response, status=200):
    require(response.get('http_status') == status, 'APPLE_HTTP_' + str(response.get('http_status', 0)))
    require(isinstance(response.get('body'), dict), 'APPLE_RESPONSE_SHAPE')
    return response['body']


def matching(api, spki):
    body = success(api('list', {}))
    require(not body.get('links', {}).get('next'), 'CERTIFICATE_LIST_PAGINATION_UNRESOLVED')
    rows = body.get('data')
    require(isinstance(rows, list) and len(rows) <= 200, 'CERTIFICATE_LIST_SHAPE')
    found = []
    for row in rows:
        identifier, der, actual = certificate(row)
        if actual == spki:
            found.append((identifier, der))
    require(len(found) <= 1, 'MULTIPLE_CERTIFICATES_FOR_THIS_CSR_SPKI')
    return found


def issue_or_reuse(api, spki, pem, receipt):
    found = matching(api, spki)
    if found:
        receipt['issuance_action'] = 'REUSED_EXISTING_MATCHING_SPKI'
        return found[0]
    receipt['post_attempted'] = True
    response = api('issue', {'data': {'type': 'certificates', 'attributes':
                                    {'certificateType': 'DISTRIBUTION', 'csrContent': pem}}})
    if response.get('http_status') == 201:
        result = certificate(success(response, 201).get('data'))
        require(result[2] == spki, 'ISSUED_CERTIFICATE_SPKI_MISMATCH')
        receipt['issuance_action'] = 'ISSUED_ONCE'
        return result[:2]
    # Never repeat POST, revoke or alter another identity. An ambiguous response
    # may follow a successful issuance, so reconcile this public key by GET.
    if response.get('http_status') in (0, 408, 409, 500, 502, 503, 504):
        found = matching(api, spki)
        if found:
            receipt['issuance_action'] = 'RECONCILED_MATCHING_SPKI_AFTER_POST'
            return found[0]
    body = response.get('body', {})
    errors = body.get('errors', []) if isinstance(body, dict) else []
    receipt['apple_http_status'] = response.get('http_status', 0)
    receipt['apple_error_codes'] = [row['code'] for row in errors if isinstance(row, dict)
                                    and isinstance(row.get('code'), str)
                                    and re.fullmatch(r'[A-Z0-9_.-]{1,100}', row['code'])][:8]
    require(False, 'APPLE_CERTIFICATE_ISSUANCE_NOT_CONFIRMED_NO_AUTOMATIC_RETRY')


def make_api(private, key_file, receipt):
    helper = Path(__file__).with_name('ebook_certificate_api.swift')
    def api(action, payload):
        request = private / 'request.json'
        response = private / 'response.json'
        request.write_text(json.dumps(payload), encoding='utf-8')
        if response.exists():
            response.unlink()
        result = subprocess.run(['swift', str(helper), str(key_file), action, str(request), str(response)],
                                capture_output=True, timeout=75)
        require(result.returncode == 0 and response.is_file(), 'PRIVATE_API_TRANSPORT_FAILED')
        require(response.stat().st_size <= 2 * 1024 * 1024, 'PRIVATE_API_RESPONSE_LIMIT')
        value = json.loads(response.read_text(encoding='utf-8'))
        if not 200 <= value.get('http_status', 0) < 300:
            receipt['apple_http_status'] = value.get('http_status', 0)
            body = value.get('body', {})
            errors = body.get('errors', []) if isinstance(body, dict) else []
            receipt['apple_error_codes'] = [row['code'] for row in errors if isinstance(row, dict)
                                            and isinstance(row.get('code'), str)
                                            and re.fullmatch(r'[A-Z0-9_.-]{1,100}', row['code'])][:8]
        return value
    return api


def write_status(output, receipt):
    (output / 'STATUS.json').write_text(json.dumps(receipt, indent=2, sort_keys=True) + '\n',
                                      encoding='utf-8', newline='\n')
    print('EBOOK_CERTIFICATE_STATUS ' + json.dumps(receipt, sort_keys=True), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--event-file', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--validate-only', action='store_true')
    args = parser.parse_args()
    receipt = {'schema': 'ebook-distribution-certificate-v1', 'status': 'NOT_ISSUED',
               'certificate_type': 'DISTRIBUTION', 'post_attempted': False,
               'csr_private_key_received': False, 'other_certificates_modified': False,
               'revocation_attempted': False, 'keychain_identity_installed': False}
    output = args.output_dir.resolve()
    require(not output.exists() or not any(output.iterdir()), 'PUBLIC_OUTPUT_MUST_BE_EMPTY')
    output.mkdir(parents=True, exist_ok=True)
    key = os.environ.pop('APP_STORE_CONNECT_PRIVATE_KEY', '')
    try:
        require(args.event_file.stat().st_size <= 256 * 1024, 'EVENT_FILE_TOO_LARGE')
        event = json.loads(args.event_file.read_text(encoding='utf-8'))
        der, spki, pem = read_csr(event)
        receipt.update({'csr_sha256': sha(der), 'csr_spki_sha256': sha(spki), 'csr_signature_verified': True})
        if args.validate_only:
            receipt['status'] = 'PUBLIC_CSR_VALIDATED_NO_APPLE_CALL'
            write_status(output, receipt)
            return
        require(sys.platform == 'darwin', 'TRUSTED_MACOS_BRIDGE_REQUIRED')
        require('-----BEGIN PRIVATE KEY-----' in key, 'EXISTING_ASC_KEY_REQUIRED')
        temporary = Path(os.environ['RUNNER_TEMP']).resolve(strict=True)
        with tempfile.TemporaryDirectory(prefix='ebook-certificate-', dir=temporary) as directory:
            private = Path(directory)
            private.chmod(0o700)
            key_file = private / 'asc.p8'
            descriptor = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
                stream.write(key)
            del key
            api = make_api(private, key_file, receipt)
            identifier, issued = issue_or_reuse(api, spki, pem, receipt)
            openssl(['x509', '-inform', 'DER', '-checkend', '0', '-noout'], issued)
            receipt.update({'certificate_sha256': sha(issued),
                            'certificate_sha1_for_codesign': hashlib.sha1(issued).hexdigest().upper(),
                            'certificate_spki_sha256': sha(spki),
                            'certificate_bytes': len(issued), 'status': 'PUBLIC_CERTIFICATE_READBACK_PENDING'})
            (output / 'distribution.cer').write_bytes(issued)
            readback = certificate(success(api('read', {'id': identifier})).get('data'))
            require(readback == (identifier, issued, spki), 'CERTIFICATE_READBACK_MISMATCH')
            receipt['status'] = 'PUBLIC_CERTIFICATE_ISSUED_AND_READ_BACK'
            receipt['public_der_sha256_readback_verified'] = True
        write_status(output, receipt)
    except Exception as error:
        receipt['failure_code'] = str(error) if isinstance(error, CertificateError) else type(error).__name__
        if receipt['status'] != 'PUBLIC_CERTIFICATE_READBACK_PENDING':
            receipt['status'] = 'FAILED_NO_CONFIRMED_CERTIFICATE'
        write_status(output, receipt)
        raise SystemExit(2)


if __name__ == '__main__':
    try:
        main()
    except CertificateError as error:
        print('EBOOK_CERTIFICATE_FAILED ' + str(error))
        raise SystemExit(2)
