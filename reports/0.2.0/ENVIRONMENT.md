# 0.2.0 build and review environment

- Baseline `a0c925fc4120f39ef47df69b5874814189e13f94` on main, working branch `codex/lecture-asset-0-2`, [draft PR 27](https://github.com/Zhangsfish/lecture-asset/pull/27).
- Product source, Release checks, signing and upload pinned to `6350493e4b1f47bfe9186eea170d3e00531cde3e`. The owner-facing app version is 0.2.0 (37.1). Bundle ID com.zhangsfish.lectureasset. Deployment target iOS 18.0.
- GitHub-hosted macos-26, Xcode 26.6 (17F113), XcodeGen 2.46.0 with checksum verification. The permission evidence records macOS 26.7.3 and iOS SDK 26.5. GitHub Actions links identify the actual checkouts, independent of the PR head.
- Local production used Windows, Node 24.15.0, GSAP 3.15.0, Chrome, the pre-existing v2 fonts, Python, OpenCV and FFmpeg. Browser, font and image fingerprints are in the film review directory. No fonts, private Apple data, tester identifiers, signed IPA or account details are included.

## Commands and evidence

Commands are recorded for audit. The already-uploaded version must not be submitted a second time.

```sh
python scripts/test_s05_r2_release.py
python scripts/check_localization.py --output .work/locals.json
git diff --check
gh workflow run s05-app-review-remediation.yml --ref codex/lecture-asset-0-2
gh workflow run s05-store-screenshots.yml --ref codex/lecture-asset-0-2 -f preview_pair=true
gh workflow run s00-testflight.yml --ref codex/lecture-asset-0-2 -f operation=upload -f expected_source_sha=6350493e4b1f47bfe9186eea170d3e00531cde3e
```

- The [native permission matrix](https://github.com/Zhangsfish/lecture-asset/actions/runs/48999659836) ran at `a230d91eabeca390ed66fa8c3513c90e23fb6173`. It used real system choices on disposable iPhone 17 Pro Max and iPad Air 11-inch (M3) simulators, PhotoKit readback and relaunch. Only ConfirmationView changed in App after that run, outside the permission path.
- The [internal upload](https://github.com/Zhangsfish/lecture-asset/actions/runs/49001175776) reran the package suites, Release compilation and 13 app-hosted XCTest cases. It checked build availability and the one-person internal group directly before signing. Distribution signing and the final binary were checked after export and before validation and upload. The unused profile capability and actual signed entitlements are recorded separately in TEST_RESULTS.json.
- Preliminary runs are not counted as final successes. [First capture](https://github.com/Zhangsfish/lecture-asset/actions/runs/48997834876) missed the Photos dialog. [Second capture](https://github.com/Zhangsfish/lecture-asset/actions/runs/48998811901) attempted PDF preview before the remote share sheet had disappeared. Its attachment named PDF was the share sheet and was discarded. Superseded jobs were cancelled. The [pre-grant attempt](https://github.com/Zhangsfish/lecture-asset/actions/runs/49001130057) did not see the grid in either language. The replacement [bilingual capture](https://github.com/Zhangsfish/lecture-asset/actions/runs/49006385063) uses fresh simulators with the same real Photos prompt helper as the permission matrix. Its checkout is `a34a14717a4c069755f5fb5f4d6da722c083cf49`. Git shows identical App, AppResources, Packages, project and schema trees to the signed commit. Only UI tests and capture tooling changed.
- See [film source and rendering instructions](../../marketing/video/v3/README.md). The local review player and both complete video files stay on the owner's computer. The review folder in Git contains proof sheets and machine-readable validation.
