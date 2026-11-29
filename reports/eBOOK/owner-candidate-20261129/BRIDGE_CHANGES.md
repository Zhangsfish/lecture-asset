# eBOOK owner candidate bridge changes

Owner2026-11-29 requests audit remediation and a genuinely installable candidate
for phone testing/recording. This bridge does not submit for review or release.

Base: fe5989794e9c4efbf7dbb02f585c27ba7f8a3839, existing branch only.

- The existing1.0 path now checks the actual unsigned archive's four compiled
  English/Chinese tables, exact marketing/build and source values.
- The existing signed-export verifier repeats the compiled localization check
  only when EBOOK_EXPECTED_VERSION=1.0. The internal0.1.0 path stays unchanged.
- Current reader validate_resources also verifies actual App privacy reasons;
  existing unsigned/signed checks call that reader function rather than a copy.
- SDK audit runs on actual archive+private link map and then actual signed IPA,
  using the archive reference. Missing upstream material remains explicitly
  BLOCKED for public readiness. Owner testing is not public clearance.
- Both manual public entrypoints retain only selected safe audit JSON files.
  IPA, profile, account IDs, link map, keys and novels are not artifacts.

Local checks2026-11-29 on existing Windows Python3.11.11/Git Bash:
6/6 existing synthetic bridge contract tests PASS; py_compile of the changed
verifier/public contract PASS; bash -n PASS; git diff --check PASS. These are
tooling checks, not actual Xcode/signing/Apple results. Actual run/build/source
and signed checks will be recorded in the eBOOK remediation delivery report.

No signing key, certificate, account agreement, old frozen internal source or
Lecture Asset application implementation was changed. No review/public release.
