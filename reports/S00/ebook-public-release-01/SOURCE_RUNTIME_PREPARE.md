# Source-runtime bridge preparation and signing — 2026-12-01

Status: LOCAL_CONTRACTS_PASS / MACOS_SIGNING_VALIDATION_PENDING.
Bridge base: ea9ffcc0d752af2f47d714a8670345f0be942401. The implementation targets
the source-runtime tools present in reader c012b23; an actual run must provide the
complete reviewed/tested reader SHA. Existing 55.1 evidence remains historical and
unchanged. Actual runs carry separate issuance, signing, archive and upload receipts.

The registered `s00-testflight.yml` accepts optional boolean `source_runtime`,
default false. The source path supports `public-prepare` and `public-upload`.
An upload requires the exact certificate SHA-1 fingerprint. The explicitly
selected certificate and a valid signature are checked before archiving or
opening App Store Connect credentials. Status and existing-group delivery use
their existing operations. The standalone public workflow has equivalent logic.

Preparation first proves a clean checkout at the exact 40-character reader SHA.
The pinned reader's source builder produces the device/simulator XCFramework
using the fixed ORT33ca962 source, audited privacy resources and CPU Release
configuration. The reader's real source-package verifier checks actual bytes.
Only then is the source variant of the Xcode project generated. The new contract
allows only unstaged changes to the generator's two exact output paths and checks
their bytes against `generate(True)`; modified source, staged changes, unknown
files, renames or hand-edited project contents fail closed.

The usual paired no-map/map archives, unchanged executable proof, static ORT
link proof, model/notices and localization checks remain. If Xcode copies an
unused static framework, its new privacy resources may be removed only when each
is byte-identical to both the pinned resource and its explicit host App bundle;
the host declarations remain. Unknown framework contents retain the existing
no-removal behavior. The source archive uses `audit_source_runtime.py`, never the
historical vendor-ZIP audit. Safe summaries remain under `build/owner-release/`.

Marketing version remains1.0. The build is still the actual workflow run number
and attempt, not a caller-chosen or reused55.1. This preparation neither runs the
native formats regression nor converts its prior evidence into a new PASS.
The parent's source-SDK regression/audit must cover the actual candidate.

The owner authorized a new Apple Distribution certificate for this SDK on
December 1. The certificate operation submits a public CSR via the existing
App Store Connect credentials. It reuses a unique matching public key if that
key already has a valid certificate. The source signature step uses an isolated
temporary keychain and emits a receipt for the exact independently compiled
package. The app export uses its existing App Store Connect credentials. Final
archive and signed IPA audits record the actual linked code and privacy resources.

Local validation covers the original release contracts, source SDK signing
contracts and certificate issuance contracts. The tests exercise credential
scope, exact source-package bytes, stable signing identity and certificate
issuance by public key. Evidence for actual macOS signing and Apple processing
belongs in the candidate's delivery record.
