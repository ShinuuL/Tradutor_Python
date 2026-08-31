# Fluent Night Shell Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver the accessible, four-stage Fluent Night shell without starting sidecars or adding phase-9 forms.

**Architecture:** `App` becomes a `WorkflowProvider`-backed shell assembled from focused UI components. Shared CSS defines all Fluent Night tokens, layout, interaction states, motion, and contrast audit; workflow state remains the source of truth for the selected stage and current job.

**Tech Stack:** React 19, TypeScript, Vite, Vitest, Testing Library, Radix Tooltip/Dialog, CSS.

**Spec:** `docs/superpowers/specs/2026-08-31-task-8-fluent-night-shell-design.md`

## Global Constraints

- Target Windows 11 x64, WebView2 and Tauri 2; do not invoke sidecars from React.
- No phase-9 forms, review table, apply/restore behavior, persistence, or packaging work.
- Colours, spacing, radii, focus, and motion live only in the shared stylesheet.
- The shell remains safe and usable without a project, during errors, or when a sidecar is unavailable.
- No test writes to a game folder.

---

### Task 1: Establish component contracts and workflow-safe stage navigation

**Files:**
- Create: `desktop/src/components/StageNavigation.tsx`
- Modify: `desktop/src/state/workflow.tsx`
- Test: `desktop/src/state/workflow.test.tsx`
- Test: `desktop/src/components/StageNavigation.test.tsx`

**Interfaces:**
- Produces `StageNavigation({ activeStage, status, onStageSelect })`.
- Produces `canSelectStage(state, stage): boolean` so blocked future stages cannot be activated.

- [x] Write reducer and navigation tests covering blocked future stages, current `aria-current="step"`, and returning to an available earlier stage.
- [x] Run the focused tests and observe failure because the selector and navigation component do not exist.
- [x] Add the selector and component with native buttons, stage labels, status text/icons, and disabled inaccessible stages.
- [x] Run focused tests and verify they pass.

### Task 2: Build accessible shared feedback and activity components

**Files:**
- Create: `desktop/src/components/StatusBanner.tsx`
- Create: `desktop/src/components/InfoTooltip.tsx`
- Create: `desktop/src/components/ConfirmDialog.tsx`
- Create: `desktop/src/components/JobProgress.tsx`
- Create: `desktop/src/components/ActivityBar.tsx`
- Create: `desktop/src/components/LogPanel.tsx`
- Test: `desktop/src/components/feedback.test.tsx`

**Interfaces:**
- `JobProgress({ completed, total? })` renders a native `<progress>` only with a known total.
- `ActivityBar({ state, onCancel })` exposes cancellation only while `state.status === "running"`.
- `LogPanel({ entries, terminalError? })` renders `role="log"` and an independent `role="alert"` for terminal errors.

- [x] Write failing component tests for status text/icon, known and unknown progress, conditional cancellation, log semantics, tooltip hover/focus/Escape, and dialog focus restoration.
- [x] Run the component tests and observe their expected missing-module failures.
- [x] Implement the minimal typed components using Radix primitives for tooltip and dialog.
- [x] Run focused tests and verify all assertions pass.

### Task 3: Assemble AppShell and Fluent Night stylesheet

**Files:**
- Create: `desktop/src/styles/fluent-night.css`
- Modify: `desktop/src/App.tsx`
- Modify: `desktop/src/main.tsx`
- Test: `desktop/src/App.test.tsx`

**Interfaces:**
- `App` wraps `AppShell` in `WorkflowProvider`.
- `AppShell` exposes skip link, header, stage navigation, active-stage placeholder, activity bar, and collapsible technical log.

- [x] Expand App tests to assert landmarks, skip target, stage order, initial blocked state, and safe no-project copy.
- [x] Run the App test and observe failure against the old minimal markup.
- [x] Compose the shell from Tasks 1–2 and import the tokenized stylesheet.
- [x] Implement responsive local-scroll layout, 44px control targets, reduced-motion override, and 2px `:focus-visible` treatment in CSS.
- [x] Document each approved colour token’s foreground/background contrast ratio in CSS comments.
- [x] Run App and component tests and verify they pass.

### Task 4: Phase gate verification

**Files:**
- Modify: `docs/superpowers/plans/2026-08-31-task-8-fluent-night-shell.md` (mark completed only after evidence)

- [x] Run `npm.cmd test -- --run` from `desktop`.
- [x] Run `npm.cmd run lint` from `desktop`.
- [x] Run `npm.cmd run build` from `desktop`.
- [x] Inspect the final diff against Task 8’s out-of-scope list and report the verification result before beginning Task 9.
