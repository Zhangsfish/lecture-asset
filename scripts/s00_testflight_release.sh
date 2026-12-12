#!/usr/bin/env bash
# Runs only inside the explicitly triggered macOS GitHub Actions release step.
# Keep every Apple secret in Actions Secrets; never print raw xcodebuild signing logs.
set -euo pipefail
set +x
umask 077

operation="${1:-prepare-only}"
case "$operation" in
  prepare-only) exit 0 ;;
  preflight-only|status-only|upload) ;;
  *) exit 2 ;;
esac
[[ "${GITHUB_EVENT_NAME:-}" == workflow_dispatch ]] || exit 2
[[ "$(git rev-parse HEAD)" == "${GITHUB_SHA:?}" ]] || exit 2
python3 - <<'PY'
import json, os
candidate = json.load(open("scripts/internal-preview.json"))
assert os.environ["APPLE_TEAM_ID"] == candidate["team_id"]
assert os.environ["PREVIEW_BUILD"] == candidate["build"]
PY

for name in APPLE_TEAM_ID APP_STORE_CONNECT_KEY_ID APP_STORE_CONNECT_ISSUER_ID APP_STORE_CONNECT_PRIVATE_KEY; do
  if [[ -z "${!name:-}" ]]; then
    echo "MISSING_GITHUB_ACTIONS_SETTING: $name"
    exit 2
  fi
done

[[ "$APPLE_TEAM_ID" =~ ^[A-Z0-9]{10}$ ]] || { echo 'INVALID_TEAM_ID_FORMAT'; exit 2; }
[[ "$APP_STORE_CONNECT_KEY_ID" =~ ^[A-Z0-9]{10}$ ]] || { echo 'INVALID_API_KEY_ID_FORMAT'; exit 2; }
[[ "$APP_STORE_CONNECT_ISSUER_ID" =~ ^[0-9a-fA-F-]{36}$ ]] || { echo 'INVALID_API_ISSUER_ID_FORMAT'; exit 2; }
[[ "$APP_STORE_CONNECT_PRIVATE_KEY" == *'-----BEGIN PRIVATE KEY-----'* ]] || { echo 'INVALID_API_KEY_FILE_FORMAT'; exit 2; }

private_dir=$(mktemp -d "$RUNNER_TEMP/internal-private.XXXXXX")
trap 'rm -rf "$private_dir"' EXIT
key_file="$private_dir/AuthKey_${APP_STORE_CONNECT_KEY_ID}.p8"
printf '%s' "$APP_STORE_CONNECT_PRIVATE_KEY" > "$key_file"
chmod 600 "$key_file"
unset APP_STORE_CONNECT_PRIVATE_KEY
evidence="$RUNNER_TEMP/internal-evidence"
export API_PRIVATE_KEYS_DIR="$private_dir"
archive="$private_dir/LectureAsset.xcarchive"
export_dir="$private_dir/export"

if [[ "$operation" == status-only ]]; then
  swift scripts/s05_rc_status.swift "$key_file" preview-poll "$evidence/asc-status.json"
  swift scripts/s05_r2_asc.swift "$key_file" preview-status "$evidence/group.json"
  exit 0
fi
swift scripts/s05_rc_status.swift "$key_file" preview-preflight "$evidence/asc-preflight.json"
swift scripts/s05_r2_asc.swift "$key_file" preview-audience "$evidence/audience.json"
if [[ "$operation" == preflight-only ]]; then exit 0; fi
test -s "$evidence/tests.json"
test -s "$evidence/release.json"
test -s "$evidence/compiled.json"
git diff --exit-code HEAD -- App AppResources Packages scripts project.yml .github/workflows

python3 - "$private_dir/export-options.plist" <<'PY'
import os, plistlib, sys
options = {"destination": "export", "method": "app-store-connect",
           "signingStyle": "automatic", "teamID": os.environ["APPLE_TEAM_ID"],
           "manageAppVersionAndBuildNumber": False}
options["testFlightInternalTestingOnly"] = True
with open(sys.argv[1], "wb") as file: plistlib.dump(options, file)
PY

private_command() {
  local stage="$1"; shift
  if "$@" > "$private_dir/$stage.log" 2>&1; then
    echo "INTERNAL_STAGE_PASS $stage"
  else
    local result=$?
    echo "INTERNAL_STAGE_FAILED $stage exit=$result"
    # Existing fixed-vocabulary diagnostics redact account/certificate/key/path data.
    python3 scripts/s00_testflight_diagnostics.py "$private_dir/$stage.log" > "$evidence/$stage-diagnostic.txt"
    cat "$evidence/$stage-diagnostic.txt"
    exit "$result"
  fi
}

# Remove only cached provisioning files on this disposable runner, not Portal assets.
for cache in "$HOME/Library/MobileDevice/Provisioning Profiles" "$HOME/Library/Developer/Xcode/UserData/Provisioning Profiles"; do
  if [[ -d "$cache" ]]; then
    find "$cache" -type f -name '*.mobileprovision' -delete
  fi
done
echo 'INTERNAL_LOCAL_PROFILE_CACHE_CLEARED'

# Proven unsigned archive path. Genuine distribution signing is checked after export.
private_command archive xcodebuild -project LectureAsset.xcodeproj -scheme LectureAsset \
  -configuration Release -destination 'generic/platform=iOS' \
  -archivePath "$archive" -derivedDataPath "$private_dir/DerivedData" \
  CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO \
  CURRENT_PROJECT_VERSION="$PREVIEW_BUILD" archive
python3 scripts/s05_rc_verify.py --preview-metadata "$archive/Products/Applications/Lecture Asset.app" "$evidence/archive-metadata.json"

private_command export xcodebuild -exportArchive -archivePath "$archive" \
  -exportOptionsPlist "$private_dir/export-options.plist" -exportPath "$export_dir" \
  -allowProvisioningUpdates -authenticationKeyPath "$key_file" \
  -authenticationKeyID "$APP_STORE_CONNECT_KEY_ID" -authenticationKeyIssuerID "$APP_STORE_CONNECT_ISSUER_ID"

ipa=$(find "$export_dir" -maxdepth 1 -type f -name '*.ipa' -print -quit)
[[ -n "$ipa" ]] || { echo 'INTERNAL_SIGNED_IPA_MISSING'; exit 1; }
ditto -xk "$ipa" "$private_dir/unpacked"
python3 scripts/s05_rc_verify.py --preview-signed "$private_dir/unpacked/Payload/Lecture Asset.app" "$ipa" "$evidence/signed-distribution.json"

python3 scripts/s05_rc_verify.py --digest "$ipa" "$evidence/signed-distribution.json" "$evidence/ipa-before-validation.json"
# Upload the exact already verified signed IPA, not an independently re-exported binary.
# API_PRIVATE_KEYS_DIR is Xcode altool's key-search mechanism; credentials stay temporary.
private_command validate xcrun altool --validate-app --file "$ipa" --type ios \
  --apiKey "$APP_STORE_CONNECT_KEY_ID" --apiIssuer "$APP_STORE_CONNECT_ISSUER_ID"
python3 scripts/s05_rc_verify.py --digest "$ipa" "$evidence/signed-distribution.json" "$evidence/ipa-before-upload.json"
private_command upload xcrun altool --upload-app --file "$ipa" --type ios \
  --apiKey "$APP_STORE_CONNECT_KEY_ID" --apiIssuer "$APP_STORE_CONNECT_ISSUER_ID"
echo "INTERNAL_UPLOAD_ACCEPTED build=$PREVIEW_BUILD code_sha=$GITHUB_SHA"
python3 - "$evidence" <<'PY'
import json, os, sys
from pathlib import Path
folder = Path(sys.argv[1])
signed = json.loads((folder / "signed-distribution.json").read_text())
(folder / "upload.json").write_text(json.dumps({
    "source": os.environ["GITHUB_SHA"], "upload": "ACCEPTED",
    "metadata": signed["metadata"], "ipa_sha256": signed["ipa_sha256"],
    "testFlightInternalTestingOnly": True
}, indent=2) + "\n")
PY
swift scripts/s05_rc_status.swift "$key_file" preview-poll "$evidence/asc-status.json"
swift scripts/s05_r2_asc.swift "$key_file" preview-internal "$evidence/group.json"
