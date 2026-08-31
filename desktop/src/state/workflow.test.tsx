import { fireEvent, render, screen } from "@testing-library/react";
import {
  canSelectStage,
  initialWorkflowState,
  useWorkflow,
  WorkflowProvider,
  workflowReducer,
} from "./workflow";

test("only selects stages whose workflow prerequisites are available", () => {
  expect(canSelectStage(initialWorkflowState, "prepare")).toBe(true);
  expect(canSelectStage(initialWorkflowState, "translate")).toBe(false);
  expect(canSelectStage(initialWorkflowState, "review")).toBe(false);
  expect(canSelectStage(initialWorkflowState, "apply")).toBe(false);

  const scanned = workflowReducer(initialWorkflowState, {
    type: "scanCompleted",
    scanJsonl: "C:/Reports/example/scan.jsonl",
  });

  expect(canSelectStage(scanned, "translate")).toBe(true);
});

function WorkflowConsumer() {
  const { state, dispatch } = useWorkflow();

  return (
    <>
      <output aria-label="Estado do fluxo">{state.status}</output>
      <button
        type="button"
        onClick={() => dispatch({
          type: "prepareConfigured",
          payload: {
            roots: ["C:/Games/example"],
            outputBase: "C:/Reports/example",
            maxFileMb: 64,
          },
        })}
      >
        Configurar preparo
      </button>
    </>
  );
}

test("shares workflow state and dispatch with descendants", () => {
  render(
    <WorkflowProvider>
      <WorkflowConsumer />
    </WorkflowProvider>,
  );

  expect(screen.getByRole("status", { name: "Estado do fluxo" })).toHaveTextContent("blocked");

  fireEvent.click(screen.getByRole("button", { name: "Configurar preparo" }));

  expect(screen.getByRole("status", { name: "Estado do fluxo" })).toHaveTextContent("ready");
});

test("keeps prepared fields when returning from translation to preparation", () => {
  const prepared = workflowReducer(initialWorkflowState, {
    type: "prepareConfigured",
    payload: {
      roots: ["C:/Games/example"],
      outputBase: "C:/Reports/example",
      maxFileMb: 64,
    },
  });
  const translated = workflowReducer(prepared, {
    type: "scanCompleted",
    scanJsonl: "C:/Reports/example/scan.jsonl",
  });

  const returned = workflowReducer(translated, { type: "stageSelected", stage: "prepare" });

  expect(returned.activeStage).toBe("prepare");
  expect(returned.prepare).toMatchObject({
    roots: ["C:/Games/example"],
    outputBase: "C:/Reports/example",
    maxFileMb: 64,
  });
  expect(returned.translate.scanJsonl).toBe("C:/Reports/example/scan.jsonl");
});

test("marks a no-tokens completion as needing review", () => {
  const running = workflowReducer(initialWorkflowState, {
    type: "jobStarted",
    jobId: "job-7",
    operation: "noTokens",
  });

  const completed = workflowReducer(running, {
    type: "jobFinished",
    jobId: "job-7",
    outcome: "needs_review",
  });

  expect(completed.status).toBe("attention");
  expect(completed.activeStage).toBe("review");
  expect(completed.job).toMatchObject({ id: "job-7", outcome: "needs_review" });
});

test("tracks progress for the active job", () => {
  const running = workflowReducer(initialWorkflowState, {
    type: "jobStarted",
    jobId: "job-progress",
    operation: "translate",
  });

  const progressed = workflowReducer(running, {
    type: "jobProgressed",
    jobId: "job-progress",
    completed: 12,
    total: 20,
  });

  expect(progressed.progress).toEqual({ completed: 12, total: 20 });
});

test("keeps a recoverable job error available to the user", () => {
  const running = workflowReducer(initialWorkflowState, {
    type: "jobStarted",
    jobId: "job-8",
    operation: "translate",
  });

  const failed = workflowReducer(running, {
    type: "jobFailed",
    jobId: "job-8",
    message: "Sidecar unavailable",
    recoverable: true,
  });

  expect(failed.status).toBe("error");
  expect(failed.error).toEqual({ message: "Sidecar unavailable", recoverable: true });
  expect(failed.job).toMatchObject({ id: "job-8", outcome: "failed" });
});

test("cancels only the active job and returns the workflow to ready", () => {
  const running = workflowReducer(initialWorkflowState, {
    type: "jobStarted",
    jobId: "job-9",
    operation: "scan",
  });

  const cancelled = workflowReducer(running, { type: "jobCancelled", jobId: "job-9" });

  expect(cancelled.status).toBe("ready");
  expect(cancelled.job).toMatchObject({ id: "job-9", outcome: "cancelled" });
});

test("maps terminal failed and cancelled events without reporting completion", () => {
  const failed = workflowReducer(
    workflowReducer(initialWorkflowState, { type: "jobStarted", jobId: "job-failed", operation: "translate" }),
    { type: "jobFinished", jobId: "job-failed", outcome: "failed" },
  );
  const cancelled = workflowReducer(
    workflowReducer(initialWorkflowState, { type: "jobStarted", jobId: "job-cancelled", operation: "scan" }),
    { type: "jobFinished", jobId: "job-cancelled", outcome: "cancelled" },
  );

  expect(failed.status).toBe("error");
  expect(failed.job).toMatchObject({ outcome: "failed" });
  expect(cancelled.status).toBe("ready");
  expect(cancelled.job).toMatchObject({ outcome: "cancelled" });
});

test("retains configurable prepare and translation fields while stages change", () => {
  const configured = workflowReducer(initialWorkflowState, {
    type: "formConfigured",
    prepare: {
      roots: ["C:/Games/example"],
      outputBase: "C:/Reports/example",
      maxFileMb: 24,
      scanOptions: {
        extensions: [".rpy", ".json"],
        context: 4,
        batchSize: 18,
        dedupe: true,
        skipPluginJs: true,
      },
    },
    translate: {
      mode: "lowCost",
      outputDir: "C:/Reports/example/translated",
      chunkSize: 12,
      threshold: 0.82,
      gameTm: "C:/Reports/example/game.tm.sqlite",
      globalTm: "C:/TM/global.tm.sqlite",
      engineUrl: "http://localhost:11434",
      engineModel: "llama3.2",
    },
  });

  const withScan = workflowReducer(configured, { type: "scanCompleted", scanJsonl: "C:/Reports/example/scan.jsonl" });
  const returned = workflowReducer(withScan, { type: "stageSelected", stage: "prepare" });

  expect(returned.prepare.scanOptions.extensions).toEqual([".rpy", ".json"]);
  expect(returned.prepare.scanOptions.batchSize).toBe(18);
  expect(returned.translate).toMatchObject({ mode: "lowCost", threshold: 0.82, engineModel: "llama3.2" });
});

test("keeps logs and artifacts from the active job and ignores a duplicate start", () => {
  const running = workflowReducer(initialWorkflowState, { type: "jobStarted", jobId: "job-10", operation: "scan" });
  const duplicate = workflowReducer(running, { type: "jobStarted", jobId: "job-11", operation: "translate" });
  const updated = workflowReducer(duplicate, { type: "jobEventLogged", jobId: "job-10", level: "info", message: "Scanning scripts" });
  const withArtifact = workflowReducer(updated, { type: "jobArtifacted", jobId: "job-10", kind: "scan", path: "C:/Reports/example/scan.jsonl" });

  expect(withArtifact.job).toMatchObject({ id: "job-10", operation: "scan" });
  expect(withArtifact.logs).toEqual([{ level: "info", message: "Scanning scripts" }]);
  expect(withArtifact.artifacts).toEqual([{ kind: "scan", path: "C:/Reports/example/scan.jsonl" }]);
});

test("retains only managed review identifiers while a selected retry job starts", () => {
  const reviewReady = workflowReducer(initialWorkflowState, {
    type: "reviewLoaded",
    projectId: "game-1",
    reportArtifactId: "artifact-7",
  });

  const retrying = workflowReducer(reviewReady, {
    type: "jobStarted",
    jobId: "job-retry",
    operation: "retry",
  });

  expect(retrying.review).toEqual({
    projectId: "game-1",
    reportArtifactId: "artifact-7",
  });
  expect(JSON.stringify(retrying.review)).not.toMatch(/path|scanJsonl|outputDir/i);
});
