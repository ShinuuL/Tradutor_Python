# Task 10 Final Review Fix Report

Date: 2026-09-02

## Scope

Completed the final security fix wave for Task 10 without discarding the in-progress work left in:

- `desktop/src-tauri/src/commands/args.rs`
- `desktop/src-tauri/src/commands/mod.rs`
- `desktop/src-tauri/src/contracts.rs`
- `desktop/src-tauri/src/jobs/supervisor.rs`
- `desktop/src-tauri/src/reports.rs`
- `desktop/src/domain/contracts.ts`
- `desktop/src/features/apply/ApplyStage.tsx`
- `desktop/src/features/apply/ApplyStage.test.tsx`
- `desktop/src/ipc/client.ts`
- `desktop/src/ipc/client.test.ts`
- `translation_reference/scripts/translate_game_text.py`
- `translation_reference/tests/test_apply_restore.py`
- `translation_reference/tests/test_cli_events.py`

## Findings Closed

1. Backups and restore manifests are validated and sealed before the first game-file write. The Python restore path now validates every backup up front, loads sealed backup bytes into memory, and uses the Rust-approved restore snapshot when present.
2. The apply summary now points to the same authoritative manifest path that the approved apply command passes to the sidecar. The sealed manifest lives inside the approved snapshot directory at `.../.apply-snapshots/<snapshot-id>/applied_manifest.json`.
3. Partial recovery artifacts remain emitted and registered. `ApplyingSink` now tracks `appliedManifest` and `restoreManifest`; restore re-registers the final manifest hash after the job finishes so future restore validation uses the current audit manifest.
4. Safe validation errors now travel as a typed DTO (`SafeCommandError` + `SafeValidationIssue`) across Rust, IPC, and React. The apply/restore UI keeps the confirmation dialog open and shows only a safe file identifier, violated rule, and next action.
5. Rust formatting was applied and re-checked with `cargo fmt --check`.

## Verification

Desktop:

- `npm.cmd test -- --run`
  - PASS: 10 files, 73 tests
- `npm.cmd run lint`
  - PASS
- `npm.cmd run build`
  - PASS

Rust:

- `cargo test --manifest-path desktop/src-tauri/Cargo.toml`
  - PASS: 95 unit tests + 4 worker contract tests
- `cargo fmt --all --manifest-path desktop/src-tauri/Cargo.toml -- --check`
  - PASS
- `cargo clippy --all-targets --all-features --manifest-path desktop/src-tauri/Cargo.toml -- -D warnings -A linker_messages`
  - PASS

Python:

- `C:/Users/kinga/AppData/Local/Programs/Python/Python312/python.exe -m unittest translation_reference.tests.test_apply_restore translation_reference.tests.test_cli_events translation_reference.tests.test_retry_selection`
  - PASS: 51 tests

Focused regression checks used during TDD/debugging:

- `cargo test restore_manifest_registration_refreshes_the_hash_after_the_job_finishes --manifest-path desktop/src-tauri/Cargo.toml`
- `cargo test apply_summary_names_the_manifest_created_by_the_authorized_snapshot --manifest-path desktop/src-tauri/Cargo.toml`
- `cargo test changed_snapshot_manifest_is_rejected_at_spawn_boundary_without_starting_sidecar --manifest-path desktop/src-tauri/Cargo.toml`
- `cargo test substituted_snapshot_file_is_rejected_at_spawn_boundary_without_starting_sidecar --manifest-path desktop/src-tauri/Cargo.toml`
- `npm.cmd test -- src/features/apply/ApplyStage.test.tsx src/ipc/client.test.ts`
- `C:/Users/kinga/AppData/Local/Programs/Python/Python312/python.exe -m unittest translation_reference.tests.test_apply_restore.ApplyRestoreTests.test_restore_validates_every_backup_before_the_first_game_write translation_reference.tests.test_apply_restore.ApplyRestoreTests.test_restore_uses_backup_bytes_sealed_before_the_first_game_write translation_reference.tests.test_apply_restore.ApplyRestoreTests.test_approved_restore_uses_frozen_backups_after_confirmation`

## Notes

- `desktop/src-tauri/tauri.dev-1421.json`, `docs/superpowers/plans/2026-08-31-task-11-integration-persistence.md`, and `graphify-out/` were left untouched and are not part of this Task 10 fix commit.
- The local Python launcher `py` was not usable in this environment, so verification used `C:/Users/kinga/AppData/Local/Programs/Python/Python312/python.exe`.
