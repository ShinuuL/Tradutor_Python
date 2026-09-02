# Task 5 Report — Integration, compatibility, and final verification

Date: 2026-09-01

## Scope

Executed only Task 5 of Task 10. Existing unrelated untracked files were preserved:

- `desktop/src-tauri/tauri.dev-1421.json`
- `docs/superpowers/plans/2026-08-31-task-11-integration-persistence.md`
- `graphify-out/`

No persistence, end-to-end test, NSIS installer, or game-file write was added.

## Required command log

| Command | Result |
| --- | --- |
| `npm test -- --run` in `desktop` | Blocked before Vitest because local PowerShell execution policy denied `npm.ps1`. No project test ran. |
| `npm.cmd test -- --run` in `desktop` (initial) | PASS: 10 files, 70 tests. |
| `npm.cmd run lint` in `desktop` (initial) | PASS: ESLint exit 0. |
| `npm.cmd run build` in `desktop` (initial) | PASS: `tsc -b` and Vite, 111 modules. |
| `cargo test` in `desktop/src-tauri` (initial) | PASS: 83 library tests, 4 worker-contract tests, doc tests. Linker emits its existing Windows `linker_messages` warning. |
| `python -m pytest translation_reference/tests/test_apply_restore.py translation_reference/tests/test_apply_manifest_migration.py translation_reference/tests/test_retry_selection.py -q` | Blocked before pytest: `python.exe` resolved to an inaccessible Store alias. |
| `py -3 -m pytest ... -q` | Launcher reported no installed Python. |
| `C:\Users\kinga\AppData\Local\Python\bin\python.exe -m pytest ... -q` | PASS: 32 tests in 1.64 s (run after approval because interpreter is outside workspace). |

## TDD correction

### Finding

`prepare_apply` accepted `translatedDir` and `gameRoot` supplied by the frontend. Although `apply_translation` itself was token-only, a caller could prepare and confirm a write for an arbitrary existing directory. This violated Task 10's registered-reference-only boundary.

### Red evidence

- `npm.cmd test -- ApplyStage.test.tsx` failed in 2 tests. Actual `prepareApply` payload contained `gameRoot` and `translatedDir` instead of only `reportArtifactId`.
- `cargo test prepare_apply_resolves_only_the_registered_report_association` initially failed to compile because `PrepareApplyRequest` did not exist.

### Correction

- Added `PrepareApplyRequest { reportArtifactId }` with `deny_unknown_fields` in Rust and the matching frontend type.
- `ApplyStage` sends only the registered review report ID. It no longer renders or submits a game-root selector/path; entering Apply requires the registered review ID.
- `ReportState::prepare_apply` now resolves the report artifact, its registered retry association, translation output, registered scan JSONL, and exactly one canonical game root on the backend. Unknown IDs, missing associations, malformed/missing roots, and multi-root scans are rejected; there is no path fallback.
- Confirm/apply and restore remain token-only at their spawn boundaries.
- Added contract, backend behavior, IPC, Apply stage, and workflow tests for the registered report request and required review registration.

### Focused verification

| Command | Result |
| --- | --- |
| `npm.cmd test -- ApplyStage.test.tsx client.test.ts` | PASS: 2 files, 17 tests. |
| `cargo test prepare_apply_` | First invocation with two filter arguments was rejected by Cargo syntax; rerun with the shared filter PASS: 2 tests. |

### Final fresh verification

| Command | Result |
| --- | --- |
| `npm.cmd test -- --run` | PASS: 10 files, 70 tests. |
| `npm.cmd run lint` | PASS. |
| `npm.cmd run build` | PASS: `tsc -b`, Vite, 111 modules. |
| `cargo test` | PASS: 85 library tests, 4 worker-contract tests, doc tests. The existing Windows linker warning remains. |
| `C:\Users\kinga\AppData\Local\Python\bin\python.exe -m pytest translation_reference/tests/test_apply_restore.py translation_reference/tests/test_apply_manifest_migration.py translation_reference/tests/test_retry_selection.py -q` | PASS: 32 tests in 1.00 s. |

## Final safety review

- Frontend production code has no `--i-approve-write-game-files` / `iApproveWriteGameFiles`; that flag is constructed only by Rust after token validation.
- `prepareApply` now sends `{ reportArtifactId }` only. `applyTranslation` and `restoreBackup` send one opaque authorization token plus their event channel. `openArtifact` sends `artifactId` only.
- Summary paths are display-only values returned by Rust; no frontend payload includes `translatedDir`, `gameRoot`, or another apply path.
- The three Python suites use `tests/tmp_apply`, `tests/tmp_manifest_fix`, and `tests/tmp_retry`. `test_retry_selection.py` refers to the repository fixture only as metadata in generated scan rows; it writes its outputs solely below `tmp_retry`. No installed or real game is targeted.
- `git diff --check` found no whitespace error. Git printed only repository-wide Windows LF-to-CRLF conversion notices.

## Commit

`b633814 test: verify task 10 review apply flows`

## Fix round 1/5 — retry refresh association

### Finding and correction

A successful selected retry rewrites `translation_report.csv`. On the next ReviewStage refresh, the changed hash correctly receives a new artifact ID, but that ID previously had no retry association. Apply therefore rejected the new registered report even though it came from the already managed scan/output flow.

`ReportState::load_review` now transfers an association only when all of these are already true: the candidate has the same canonical managed project, the same canonical output directory, and its registered scan artifact still resolves unchanged. The refreshed report ID then supports retry and `prepare_apply` without any frontend path or fallback. ReviewStage already refreshes after a terminal retry and dispatches the new report ID; its regression test now verifies that state transition.

### Added regression and boundary coverage

- Retry-modified report → reload → new report ID → managed `prepare_apply` succeeds.
- A known report without a managed association is rejected.
- Malformed scan JSONL, empty root, and multiple canonical roots are rejected.
- Existing association-refresh test now proves retry selection continues to use the original registered scan/output pair only.

### Verification

| Command | Result |
| --- | --- |
| `cargo test reloaded_retry_report_keeps_its_managed_apply_association` | RED before correction, then PASS. |
| `cargo test` | PASS: 88 library tests, 4 worker-contract tests, doc tests. |
| `npm.cmd test -- ReviewStage.test.tsx` | PASS: 12 tests. |
| `npm.cmd test -- --run` | PASS: 10 files, 70 tests. |
| `npm.cmd run lint` | PASS. |
| `npm.cmd run build` | PASS: `tsc -b`, Vite, 111 modules. |
| `C:\Users\kinga\AppData\Local\Python\bin\python.exe -m pytest translation_reference/tests/test_apply_restore.py translation_reference/tests/test_apply_manifest_migration.py translation_reference/tests/test_retry_selection.py -q` | PASS: 32 tests in 0.79 s. |

`git diff --check` reported no whitespace errors; only existing Windows LF-to-CRLF notices. The write-approval flag remains Rust-only after sealed token validation.

Commit: `1925eb8 fix: retain managed retry report association`

## Fix round 2/5 — selected retry preserves exact originating scope

### Finding and correction

When two managed scans in the same project reuse the same output directory, a selected retry could refresh `translation_report.csv` into bytes that already matched an older registered report from the other scan. The refreshed registration path reused the first matching artifact for that `path+sha`, so the new review/apply flow could inherit or overwrite the wrong scan/root association.

The retry refresh path now keeps explicit provenance instead of rediscovering it. `ReportState` records the current review artifact ID for the canonical report path, registers a fresh review artifact for each managed retry association, and reuses that tracked current artifact on `load_review`. `start_selected_retry` now propagates the source `reportArtifactId` into `TranslationArtifactSink`, which registers the refreshed CSV through `register_retry_report_from_source` rather than through scan/output fallback matching. Plain report rewrites without that registered retry provenance no longer inherit an association.

### Red and green evidence

- RED: `cargo test refreshed_retry_report_keeps_its_exact_originating_scan_association` failed because the refreshed retry report reused the competing scan's artifact ID.
- GREEN: the same test now passes and the competing report keeps its own game root while the refreshed report resolves back to the retry's original root.

### Focused verification

| Command | Result |
| --- | --- |
| `cargo test refreshed_retry_report_keeps_its_exact_originating_scan_association` | RED first: FAIL with `assertion left != right failed` because the refreshed report reused the competing artifact ID. GREEN after correction: PASS. |
| `cargo test selected_retry_resolves_registered_artifacts_into_supervisor_arguments_and_project_scope` | PASS. |
| `cargo test review_authorizes_only_registered_scan_output_associations` | PASS after updating the contract expectation: a plain changed report without registered retry provenance now returns `MissingRetryAssociation`. |
| `cargo test prepare_apply_resolves_only_the_registered_report_association` | PASS. |
| `git diff --check` | No whitespace errors; only existing Windows LF-to-CRLF warnings. |

## Fix round 3/5 — current review refresh never revives stale association

### Finding and safe behavior

`current_review_artifact_id()` still had a fallback through `register_or_reuse()`. After an unmanaged rewrite changed `translation_report.csv` and then changed it back to an old hash, `load_review()` could resurrect a historical review artifact ID that still carried an old retry/apply association. That let current report state inherit stale managed provenance instead of forcing a fresh authorization boundary.

The safe behavior is now explicit: when the currently tracked review artifact is missing or no longer matches the file on disk, `load_review()` registers a brand-new current review artifact and gives it no retry/apply association unless a managed retry path explicitly re-registers that provenance. Returning to old bytes no longer revives historical associations.

### Red and green evidence

- RED: `cargo test unmanaged_report_rewrite_back_to_old_hash_does_not_revive_stale_retry_association` failed with `assertion left != right failed` because `load_review()` reused the original associated artifact ID after an unmanaged rewrite returned to the old hash.
- GREEN: after replacing the fallback with a fresh artifact registration, the same test passes and both the changed and reverted unmanaged reports require a new managed association before `prepare_apply`.

### Added end-to-end coverage

- Added an integration-level test for `start_selected_retry_in_project` with a RetrySource-style artifact sink: preflight authorizes the current source report, the running job rewrites `translation_report.csv`, the sink registers the refreshed CSV through the source report provenance, `load_review()` returns the new current review artifact, and `prepare_apply()` still resolves the original game root even when another managed scan previously registered the same output path and final CSV bytes.

### Focused verification

| Command | Result |
| --- | --- |
| `cargo test unmanaged_report_rewrite_back_to_old_hash_does_not_revive_stale_retry_association` | RED first: FAIL with reused historical artifact ID after reverting to the old hash. GREEN after correction: PASS. |
| `cargo test selected_retry_refreshes_review_with_exact_source_association_end_to_end` | PASS. |
| `cargo test review_authorizes_only_registered_scan_output_associations` | PASS. |
| `cargo test prepare_apply_resolves_only_the_registered_report_association` | PASS. |
| `cargo test refreshed_retry_report_keeps_its_exact_originating_scan_association` | PASS. |
| `cargo test review_authorizes_only_registered_scan_output_associations prepare_apply_resolves_only_the_registered_report_association refreshed_retry_report_keeps_its_exact_originating_scan_association` | Command rejected by Cargo syntax because it accepts one filter argument; reran the affected tests individually and all passed. |
| `git diff --check` | No whitespace errors; only existing Windows LF-to-CRLF warnings. |
