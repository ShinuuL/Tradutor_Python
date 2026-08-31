# Preparar e Traduzir Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement the safe Prepare and Translate stages and their typed Rust/IPC contracts.

**Architecture:** React form state remains in `WorkflowProvider`; it calls specific IPC functions only. Rust accepts validated scan options and returns typed adapter detection, while job events update the reducer without allowing arbitrary executable or argument input.

**Tech Stack:** React, TypeScript, Vitest/Testing Library, Tauri 2, Rust, serde.

**Spec:** `docs/superpowers/specs/2026-08-31-task-9-prepare-translate-design.md`

## Global Constraints

- Scanner remains read-only; React never reads game folders or builds shell commands.
- Rust revalidates all paths and numeric limits.
- No review table, apply/restore confirmation, historical persistence, or NSIS work.
- The Phase 8 suite remains a required regression gate.

---

### Task 1: Typed scan options and adapter detection

**Files:**
- Modify: `desktop/src-tauri/src/contracts.rs`
- Modify: `desktop/src-tauri/src/commands/mod.rs`
- Modify: `desktop/src-tauri/src/commands/args.rs`
- Modify: `desktop/src/domain/contracts.ts`
- Modify: `desktop/src/ipc/client.ts`
- Test: Rust contract and command tests; `desktop/src/ipc/client.test.ts`

- [ ] Add failing tests for serializing validated scan options and a typed `detect_adapters` response.
- [ ] Run focused Rust and IPC tests to observe missing fields/command failures.
- [ ] Add `ScanOptions`, `AdapterDetection`, a restricted `detect_adapters` command, and typed client wrapper.
- [ ] Run focused tests to verify valid DTOs reach only their declared commands.

### Task 2: Workflow form and job-event state

**Files:**
- Modify: `desktop/src/state/workflow.tsx`
- Test: `desktop/src/state/workflow.test.tsx`

- [ ] Write failing reducer tests for retained prepare/translation values, log/artifact events, duplicate-job protection, and `needs_review` navigation.
- [ ] Run the reducer tests and observe missing actions/state.
- [ ] Add minimal typed actions and reducer handling.
- [ ] Run reducer tests to verify pass.

### Task 3: Prepare and Translate UI

**Files:**
- Create: `desktop/src/features/prepare/PrepareStage.tsx`
- Create: `desktop/src/features/translate/TranslateStage.tsx`
- Modify: `desktop/src/App.tsx`
- Modify: `desktop/src/styles/fluent-night.css`
- Test: focused feature and App tests

- [ ] Write failing tests for required paths, presets, advanced options, all modes, conditional Ollama fields, TM fields, no-token payload exclusion, low-cost threshold, start/cancel/progress, and adapter fallback text.
- [ ] Run focused tests to observe missing feature modules.
- [ ] Implement forms with native controls, Dialog picker calls, typed IPC calls, and accessible persistent descriptions/tooltips.
- [ ] Run feature tests to verify pass.

### Task 4: Phase gates

- [ ] Run React tests, lint, and build.
- [ ] Run focused Rust tests for contracts and commands.
- [ ] Re-run Phase 8 tests and inspect scope before advancing to Task 10.
