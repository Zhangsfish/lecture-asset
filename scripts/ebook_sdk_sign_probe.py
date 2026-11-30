"""Build only a disposable native C signing diagnostic; never a runtime SDK."""
import hashlib
from pathlib import Path
import platform
import plistlib
import re


def sample_payload(framework):
    """Hash sample contents while excluding the root signature added later."""
    result = {}
    for path in sorted(framework.rglob('*')):
        if path.is_symlink():
            raise ValueError('Diagnostic sample symlink')
        if not path.is_file():
            continue
        relative = path.relative_to(framework).as_posix()
        if relative.startswith('_CodeSignature/'):
            continue
        if path.stat().st_size > 2 * 1024 * 1024 or len(result) >= 64:
            raise ValueError('Diagnostic sample size')
        result[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def build_sample(work, run):
    """Use installed Xcode tools to compile actual device/simulator archives."""
    work.mkdir(parents=True, exist_ok=False)
    source = work / 'sample.c'
    source.write_text('int ebook_sdk_diagnostic_add(int a, int b) { return a + b; }\n', encoding='utf-8')
    simulator_arch = 'arm64' if platform.machine().lower() in ('arm64', 'aarch64') else 'x86_64'
    privacy = {'NSPrivacyTracking': False, 'NSPrivacyTrackingDomains': [],
               'NSPrivacyCollectedDataTypes': [], 'NSPrivacyAccessedAPITypes': []}
    frameworks, slices = [], []
    for sdk, arch in [('iphoneos', 'arm64'), ('iphonesimulator', simulator_arch)]:
        framework = work / sdk / 'DiagnosticSDK.framework'
        headers, modules = framework / 'Headers', framework / 'Modules'
        headers.mkdir(parents=True); modules.mkdir()
        (headers / 'DiagnosticSDK.h').write_text('int ebook_sdk_diagnostic_add(int a, int b);\n', encoding='utf-8')
        (modules / 'module.modulemap').write_text(
            'framework module DiagnosticSDK { umbrella header "DiagnosticSDK.h" export * module * { export * } }\n',
            encoding='utf-8')
        info = {'CFBundleExecutable': 'DiagnosticSDK', 'CFBundleIdentifier': 'org.ebook.diagnostic.sdk',
                'CFBundleName': 'DiagnosticSDK', 'CFBundlePackageType': 'FMWK',
                'CFBundleInfoDictionaryVersion': '6.0', 'CFBundleVersion': '1',
                'CFBundleShortVersionString': '1.0', 'MinimumOSVersion': '17.0',
                'CFBundleSupportedPlatforms': ['iPhoneOS' if sdk == 'iphoneos' else 'iPhoneSimulator']}
        (framework / 'Info.plist').write_bytes(plistlib.dumps(info))
        (framework / 'PrivacyInfo.xcprivacy').write_bytes(plistlib.dumps(privacy))
        # The integer-only sample uses none of Apple's required-reason APIs.
        # This nested diagnostic bundle is not a declaration for real Protobuf.
        nested = framework / 'DiagnosticPrivacy.bundle'; nested.mkdir()
        (nested / 'Info.plist').write_bytes(plistlib.dumps({
            'CFBundleIdentifier': 'org.ebook.diagnostic.privacy', 'CFBundlePackageType': 'BNDL',
            'CFBundleName': 'DiagnosticPrivacy', 'CFBundleVersion': '1'}))
        (nested / 'PrivacyInfo.xcprivacy').write_bytes(plistlib.dumps(privacy))
        sdk_path = run(['/usr/bin/xcrun', '--sdk', sdk, '--show-sdk-path'], 'PROBE_SDK_PATH').decode().strip()
        target = f'{arch}-apple-ios17.0' + ('-simulator' if sdk == 'iphonesimulator' else '')
        obj, binary = work / (sdk + '.o'), framework / 'DiagnosticSDK'
        run(['/usr/bin/xcrun', '--sdk', sdk, 'clang', '-target', target, '-isysroot', sdk_path,
             '-std=c11', '-O2', '-c', str(source), '-o', str(obj)], 'PROBE_NATIVE_COMPILE')
        run(['/usr/bin/xcrun', '--sdk', sdk, 'libtool', '-static', '-o', str(binary), str(obj)], 'PROBE_STATIC_ARCHIVE')
        actual_arch = run(['/usr/bin/lipo', '-archs', str(binary)], 'PROBE_ACTUAL_ARCH').decode().strip()
        if actual_arch != arch or binary.read_bytes()[:8] != b'!<arch>\n':
            raise ValueError('Diagnostic static archive architecture')
        frameworks.append(framework)
        slices.append({'platform': sdk, 'architecture': arch,
                       'binary_sha256': hashlib.sha256(binary.read_bytes()).hexdigest(),
                       'binary_bytes': binary.stat().st_size})
    combined = work / 'DiagnosticSDK.xcframework'
    run(['/usr/bin/xcodebuild', '-create-xcframework', *[s for f in frameworks for s in ['-framework', str(f)]],
         '-output', str(combined)], 'PROBE_XCFRAMEWORK_ASSEMBLY')
    xcode = run(['/usr/bin/xcodebuild', '-version'], 'PROBE_XCODE_VERSION').decode()
    version = re.findall(r'^(?:Xcode [0-9.]+|Build version [A-Za-z0-9]+)$', xcode, re.M)
    manifests = list(combined.rglob('PrivacyInfo.xcprivacy'))
    if len(manifests) != 4 or any(plistlib.loads(p.read_bytes()) != privacy for p in manifests):
        raise ValueError('Diagnostic manifest assembly')
    return combined, {'native_build': 'ACTUAL_APPLE_CLANG_C_STATIC_ARCHIVES', 'xcode': version,
                      'slices': slices, 'sample_privacy_manifests_verified': len(manifests)}
