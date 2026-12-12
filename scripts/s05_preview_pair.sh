#!/bin/bash
# Fresh disposable simulators only. Real Photos prompt, no share completion or deletion.
set -euo pipefail

derived="$RUNNER_TEMP/PreviewDerived"
out="$RUNNER_TEMP/release-preview"
mkdir "$out"
git rev-parse HEAD > "$out/SOURCE_SHA"
xcodegen generate --spec project.yml
runtime=$(xcrun simctl list runtimes -j | python3 -c '
import json, sys
ios = [r for r in json.load(sys.stdin)["runtimes"] if r["name"].startswith("iOS") and r["isAvailable"]]
print(max(ios, key=lambda r: tuple(map(int, r["version"].split("."))))["identifier"])')
build=$(python3 -c 'import json; print(json.load(open("scripts/internal-preview.json"))["build"])')
base=(xcodebuild -project LectureAsset.xcodeproj -scheme LectureAsset -configuration Release
      -derivedDataPath "$derived" CURRENT_PROJECT_VERSION="$build" CODE_SIGN_IDENTITY=- CODE_SIGNING_ALLOWED=YES ENABLE_TESTABILITY=YES
      ONLY_ACTIVE_ARCH=YES -parallel-testing-enabled NO)
device=
dispose() {
    if [[ -n "$device" ]]; then
        xcrun simctl shutdown "$device" || true
        xcrun simctl delete "$device" || true
        device=
    fi
}
trap dispose EXIT
failed=0
for lang in en zh-hans; do
    if [[ "$lang" == en ]]; then
        language=en
        locale=en_US
        test=S05StoreScreenshotsUITests/testEnglishReleasePreview
    else
        language=zh-Hans
        locale=zh_CN
        test=S05ChineseStoreScreenshotsUITests/testChineseReleasePreview
    fi
    device=$(xcrun simctl create "Release preview $lang" com.apple.CoreSimulator.SimDeviceType.iPhone-17-Pro-Max "$runtime")
    destination="platform=iOS Simulator,id=$device"
    xcrun simctl boot "$device"
    if [[ "$lang" == en ]]; then
        "${base[@]}" -destination "$destination" -quiet build-for-testing
    fi
    xcrun simctl bootstatus "$device" -b
    xcrun simctl spawn "$device" defaults write NSGlobalDomain AppleLanguages -array "$language"
    xcrun simctl spawn "$device" defaults write NSGlobalDomain AppleLocale "$locale"
    xcrun simctl shutdown "$device"
    xcrun simctl boot "$device"
    xcrun simctl bootstatus "$device" -b
    xcrun simctl ui "$device" appearance light
    xcrun simctl status_bar "$device" override --time '9:41' --dataNetwork wifi --wifiMode active --wifiBars 3 --batteryState charged --batteryLevel 100
    xcrun simctl addmedia "$device" reports/S05/store-screenshots-01/fixtures/lecture-*.jpg
    result="$RUNNER_TEMP/preview-$lang.xcresult"
    attachments="$RUNNER_TEMP/preview-$lang-attachments"
    if ! "${base[@]}" -destination "$destination" -only-testing:"LectureAssetUITests/$test" \
            -resultBundlePath "$result" test-without-building; then
        failed=1
    fi
    dispose
    # A failed locale must not prevent collection of safe evidence for the other.
    if ! xcrun xcresulttool export attachments --path "$result" --output-path "$attachments" ||
       ! python3 scripts/export_preview_pair.py "$lang" "$attachments" "$out"; then
        failed=1
    fi
done
exit "$failed"
