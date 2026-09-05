import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { JobOutcome, PersistedJob, PersistenceHydration } from "../domain/contracts";
import { PrepareStage } from "../features/prepare/PrepareStage";
import { loadJobHistory, loadPersistedState, savePreferences } from "../ipc/client";
import {
  canSelectStage,
  startPersistenceHydration,
  toDisplayPath,
  initialWorkflowState,
  useWorkflow,
  WorkflowProvider,
  workflowReducer,
} from "./workflow";

vi.mock("../ipc/client", () => ({
  loadJobHistory: vi.fn(),
  loadPersistedState: vi.fn(),
  savePreferences: vi.fn(),
}));

const loadJobHistoryMock = vi.mocked(loadJobHistory);
const loadPersistedStateMock = vi.mocked(loadPersistedState);
const savePreferencesMock = vi.mocked(savePreferences);

const hydration: PersistenceHydration = {
  schemaVersion: 1,
  preferences: {
    lastReportDirectory: "C:/Reports/recent",
    engineUrl: "http://127.0.0.1:11434",
    engineModel: "qwen2.5",
    scanPreset: "completo",
    maxFileMb: 32,
    scanContext: 8,
    scanBatchSize: 12,
    dedupe: false,
    skipPluginJs: false,
    translationMode: "lowCost",
    chunkSize: 9,
    lowCostThreshold: 0.67,
  },
  recentProjects: [{ projectId: "game-1", projectDirectory: "C:/Projects/game-1" }],
};

beforeEach(() => {
  loadPersistedStateMock.mockReset();
  loadJobHistoryMock.mockReset();
  savePreferencesMock.mockReset();
  loadPersistedStateMock.mockReturnValue(new Promise(() => undefined));
  loadJobHistoryMock.mockReturnValue(new Promise(() => undefined));
  savePreferencesMock.mockResolvedValue(hydration);
});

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

  const configuredForApply = workflowReducer(scanned, {
    type: "formConfigured",
    prepare: {
      ...scanned.prepare,
      roots: ["C:/Games/example"],
    },
    translate: {
      ...scanned.translate,
      outputDir: "C:/Reports/example/translated",
    },
  });
  const translating = workflowReducer(configuredForApply, {
    type: "jobStarted",
    jobId: "translation-ready-for-apply",
    operation: "translate",
  });
  const translated = workflowReducer(translating, {
    type: "jobFinished",
    jobId: "translation-ready-for-apply",
    outcome: "succeeded",
  });

  expect(canSelectStage(translated, "apply")).toBe(false);

  const reviewed = workflowReducer(translated, {
    type: "reviewLoaded",
    projectId: "example",
    reportArtifactId: "report-registered-1",
  });

  expect(canSelectStage(reviewed, "apply")).toBe(true);

  const applySelected = workflowReducer(reviewed, { type: "stageSelected", stage: "apply" });
  const applying = workflowReducer(applySelected, {
    type: "jobStarted",
    jobId: "apply-job-kept-visible",
    operation: "apply",
  });

  expect(canSelectStage(applying, "apply")).toBe(true);
});

// Retomar um resultado ja traduzido nao executa job nenhum: o usuario
// vincula a pasta, revisa e quer justamente aplicar. Exigir um job
// bem-sucedido NESTA sessao trancava Aplicar para sempre nesse fluxo — que
// e o unico em que a etapa e o objetivo. O host revalida a associacao e
// sela o resumo antes de qualquer escrita, entao a porta aqui e navegacao.
test("unlocks apply for a resumed managed report that has no job in this session", () => {
  const linked = workflowReducer(initialWorkflowState, {
    type: "reviewLoaded",
    projectId: "Lulumachi",
    reportArtifactId: "report-registered-7",
  });

  expect(canSelectStage(linked, "apply")).toBe(true);

  // Sem relatorio gerenciado registrado continua fechada.
  expect(canSelectStage(initialWorkflowState, "apply")).toBe(false);
});

test("keeps apply out of the way while a job is still running", () => {
  const linked = workflowReducer(initialWorkflowState, {
    type: "reviewLoaded",
    projectId: "Lulumachi",
    reportArtifactId: "report-registered-7",
  });
  const running = workflowReducer(linked, {
    type: "jobStarted",
    jobId: "reapply-1",
    operation: "retry",
  });

  expect(running.status).toBe("running");
  expect(canSelectStage(running, "apply")).toBe(false);

  const finished = workflowReducer(running, {
    type: "jobFinished",
    jobId: "reapply-1",
    outcome: "succeeded",
  });

  expect(canSelectStage(finished, "apply")).toBe(true);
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

test("clears a stale review pair before a new no-tokens job can finish", () => {
  const staleReview = workflowReducer(initialWorkflowState, {
    type: "reviewLoaded",
    projectId: "older-game",
    reportArtifactId: "older-report-artifact",
  });

  const running = workflowReducer(staleReview, {
    type: "jobStarted",
    jobId: "fresh-no-tokens",
    operation: "noTokens",
  });

  expect(running.review).toBeUndefined();
});

test("uses the current job managed project when a fresh no-tokens run needs review", () => {
  const staleReview = workflowReducer(initialWorkflowState, {
    type: "reviewLoaded",
    projectId: "older-game",
    reportArtifactId: "older-report-artifact",
  });
  const running = workflowReducer(staleReview, {
    type: "jobStarted",
    jobId: "fresh-no-tokens",
    operation: "noTokens",
    projectId: "fresh-game",
  });

  const completed = workflowReducer(running, {
    type: "jobFinished",
    jobId: "fresh-no-tokens",
    outcome: "needs_review",
  });

  expect(completed.review).toEqual({ projectId: "fresh-game" });
  expect(JSON.stringify(completed.review)).not.toMatch(/older-game|older-report-artifact/);
});

test("opens review for a completed full translation from its managed project", () => {
  const running = workflowReducer(initialWorkflowState, {
    type: "jobStarted",
    jobId: "full-translation",
    operation: "translate",
    projectId: "lulumachi",
  });

  const completed = workflowReducer(running, {
    type: "jobFinished",
    jobId: "full-translation",
    outcome: "succeeded",
  });

  expect(completed.activeStage).toBe("review");
  expect(completed.review).toEqual({ projectId: "lulumachi" });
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
      scanPreset: "completo",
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

test("translation workflow state never owns free memory paths", () => {
  expect(initialWorkflowState.translate).not.toHaveProperty("gameTm");
  expect(initialWorkflowState.translate).not.toHaveProperty("globalTm");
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

test("hydrates only reusable preferences and recent managed projects", () => {
  const hydrated = workflowReducer(initialWorkflowState, {
    type: "persistenceHydrated",
    payload: hydration,
  });

  expect(hydrated.prepare).toMatchObject({
    outputBase: "C:/Reports/recent",
    maxFileMb: 32,
    scanOptions: { context: 8, batchSize: 12, dedupe: false, skipPluginJs: false },
  });
  expect(hydrated.translate).toMatchObject({
    mode: "lowCost",
    chunkSize: 9,
    threshold: 0.67,
    engineUrl: "http://127.0.0.1:11434",
    engineModel: "qwen2.5",
  });
  expect(hydrated.persistence).toMatchObject({
    hydrated: true,
    schemaVersion: 1,
    recentProjects: hydration.recentProjects,
  });
});

test("ignores destructive and operational fields injected into hydration", () => {
  const unsafePayload = {
    ...hydration,
    confirmationToken: "confirm-secret",
    authorizationToken: "authorize-secret",
    preferences: {
      ...hydration.preferences,
      roots: ["C:/Games/injected"],
      scanJsonl: "C:/Reports/injected.jsonl",
      outputDir: "C:/Games/write-here",
    },
  } as PersistenceHydration;

  const hydrated = workflowReducer(initialWorkflowState, {
    type: "persistenceHydrated",
    payload: unsafePayload,
  });

  expect(hydrated.prepare.roots).toEqual([]);
  expect(hydrated.translate).toMatchObject({ outputDir: "" });
  expect(hydrated.translate).not.toHaveProperty("gameTm");
  expect(hydrated.translate).not.toHaveProperty("globalTm");
  expect(hydrated.translate.scanJsonl).toBeUndefined();
  expect(JSON.stringify(hydrated)).not.toMatch(/confirm-secret|authorize-secret|write-here/);
});

test("stores only the requested page of terminal job history", () => {
  const page = {
    entries: [{
      jobId: "job-7",
      operation: "noTokens" as const,
      outcome: "needs_review" as const,
      exitCode: 2,
      interrupted: false,
      recordedAtUnixMs: 1234,
      artifactIds: ["artifact-1"],
    }],
    total: 51,
    page: 1,
    pageSize: 25,
    totalPages: 3,
  };

  const updated = workflowReducer(initialWorkflowState, { type: "historyLoaded", payload: page });

  expect(updated.persistence.history).toEqual(page);
  expect(updated.persistence.history.entries).toHaveLength(1);
});

function PersistenceConsumer() {
  const { state } = useWorkflow();
  return <output aria-label="Persistência">{JSON.stringify(state.persistence)}</output>;
}

test("loads persisted hydration and the first bounded history page on mount", async () => {
  const page = { entries: [], total: 0, page: 0, pageSize: 25, totalPages: 0 };
  loadPersistedStateMock.mockResolvedValue(hydration);
  loadJobHistoryMock.mockResolvedValue(page);

  render(<WorkflowProvider hydrateOnMount><PersistenceConsumer /></WorkflowProvider>);

  await waitFor(() => expect(screen.getByRole("status", { name: "Persistência" })).toHaveTextContent('"hydrated":true'));
  expect(loadPersistedStateMock).toHaveBeenCalledTimes(1);
  expect(loadJobHistoryMock).toHaveBeenCalledWith({ page: 0, pageSize: 25 });
  expect(screen.getByRole("status", { name: "Persistência" })).toHaveTextContent('"pageSize":25');
});

test("persists the selected scan preset through a whitelisted preference DTO", async () => {
  loadPersistedStateMock.mockResolvedValue(hydration);
  loadJobHistoryMock.mockResolvedValue({ entries: [], total: 0, page: 0, pageSize: 25, totalPages: 0 });

  render(
    <WorkflowProvider hydrateOnMount>
      <PrepareStage />
      <PersistenceConsumer />
    </WorkflowProvider>,
  );
  await waitFor(() => expect(screen.getByRole("status", { name: "Persistência" })).toHaveTextContent('"hydrated":true'));

  fireEvent.click(screen.getByRole("button", { name: "Auditoria" }));

  await waitFor(() => expect(savePreferencesMock).toHaveBeenCalledTimes(1));
  const saved = savePreferencesMock.mock.calls[0]?.[0];
  expect(saved).toMatchObject({
    scanPreset: "auditoria",
    // `scanContext` nao e mais escolhido por preset nem enviado ao worker;
    // segue na preferencia so por compatibilidade, com valor inerte.
    scanContext: 180,
    scanBatchSize: 8,
    dedupe: false,
    skipPluginJs: false,
  });
  expect(JSON.stringify(saved)).not.toMatch(/roots|scanJsonl|outputDir|gameTm|globalTm|token|authorization/i);
});

function LocalPreferenceEditor() {
  const { state, dispatch } = useWorkflow();
  return (
    <>
      <output aria-label="Preferências editáveis">{JSON.stringify({
        outputBase: state.prepare.outputBase,
        engineModel: state.translate.engineModel,
      })}</output>
      <button
        type="button"
        onClick={() => dispatch({
          type: "prepareConfigured",
          payload: { ...state.prepare, outputBase: "C:/Reports/local" },
        })}
      >
        Editar destino local
      </button>
    </>
  );
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((resolver) => {
    resolve = resolver;
  });
  return { promise, resolve };
}

test("keeps locally edited fields when hydration resolves late", async () => {
  const pendingHydration = deferred<PersistenceHydration>();
  loadPersistedStateMock.mockReturnValue(pendingHydration.promise);
  loadJobHistoryMock.mockResolvedValue({ entries: [], total: 0, page: 0, pageSize: 25, totalPages: 0 });
  render(<WorkflowProvider hydrateOnMount><LocalPreferenceEditor /></WorkflowProvider>);

  fireEvent.click(screen.getByRole("button", { name: "Editar destino local" }));
  pendingHydration.resolve(hydration);

  await waitFor(() => expect(screen.getByRole("status", { name: "Preferências editáveis" })).toHaveTextContent("C:/Reports/local"));
  expect(screen.getByRole("status", { name: "Preferências editáveis" })).toHaveTextContent("qwen2.5");
  await waitFor(() => expect(savePreferencesMock).toHaveBeenCalledTimes(1));
  expect(savePreferencesMock.mock.calls[0]?.[0]).toMatchObject({
    lastReportDirectory: "C:/Reports/local",
    engineModel: "qwen2.5",
  });
});

test("cleanup prevents pending hydration from dispatching after unmount", async () => {
  const pendingHydration = deferred<PersistenceHydration>();
  const pendingHistory = deferred<ReturnType<typeof initialHistoryPage>>();
  const dispatch = vi.fn();
  const cleanup = startPersistenceHydration(dispatch, {
    loadState: () => pendingHydration.promise,
    loadHistory: () => pendingHistory.promise,
  });

  cleanup();
  pendingHydration.resolve(hydration);
  pendingHistory.resolve(initialHistoryPage());
  await Promise.all([pendingHydration.promise, pendingHistory.promise]);
  await Promise.resolve();

  expect(dispatch).not.toHaveBeenCalled();
});

function initialHistoryPage() {
  return { entries: [], total: 0, page: 0, pageSize: 25, totalPages: 0 };
}

test("does not hydrate outside the Tauri runtime gate", () => {
  render(<WorkflowProvider><PersistenceConsumer /></WorkflowProvider>);

  expect(loadPersistedStateMock).not.toHaveBeenCalled();
  expect(loadJobHistoryMock).not.toHaveBeenCalled();
  expect(savePreferencesMock).not.toHaveBeenCalled();
});

test("exposes only terminal outcomes in public persisted history", () => {
  expectTypeOf<PersistedJob["outcome"]>().toEqualTypeOf<JobOutcome>();
});

function PreferenceSaveRetryConsumer() {
  const { state, dispatch } = useWorkflow();
  return (
    <>
      <output aria-label="Estado do salvamento">{JSON.stringify({
        status: state.status,
        error: state.error,
        revision: state.persistence.preferenceRevision,
        persistedRevision: state.persistence.persistedPreferenceRevision,
        failedRevision: state.persistence.failedPreferenceRevision,
      })}</output>
      <button
        type="button"
        onClick={() => dispatch({
          type: "prepareConfigured",
          payload: { ...state.prepare, outputBase: "C:/Reports/retry" },
        })}
      >
        Editar destino para salvar
      </button>
      <button
        type="button"
        onClick={() => dispatch({
          type: "translationConfigured",
          payload: { ...state.translate, engineModel: "retry-model" },
        })}
      >
        Editar modelo e tentar novamente
      </button>
    </>
  );
}

test("keeps a rejected preference revision pending and retries the latest safe edit", async () => {
  loadPersistedStateMock.mockResolvedValue(hydration);
  loadJobHistoryMock.mockResolvedValue(initialHistoryPage());
  savePreferencesMock
    .mockRejectedValueOnce(new Error("C:/private/state/snapshot-v1.json permission denied"))
    .mockResolvedValueOnce(hydration);
  render(<WorkflowProvider hydrateOnMount><PreferenceSaveRetryConsumer /></WorkflowProvider>);
  await waitFor(() => expect(loadPersistedStateMock).toHaveBeenCalledOnce());

  fireEvent.click(screen.getByRole("button", { name: "Editar destino para salvar" }));

  await waitFor(() => expect(savePreferencesMock).toHaveBeenCalledTimes(1));
  await waitFor(() => expect(screen.getByRole("status", { name: "Estado do salvamento" })).toHaveTextContent("Não foi possível salvar as preferências"));
  const failedState = screen.getByRole("status", { name: "Estado do salvamento" });
  expect(failedState).toHaveTextContent('"revision":1');
  expect(failedState).toHaveTextContent('"persistedRevision":0');
  expect(failedState).toHaveTextContent('"failedRevision":1');
  expect(failedState).not.toHaveTextContent("snapshot-v1.json");

  fireEvent.click(screen.getByRole("button", { name: "Editar modelo e tentar novamente" }));

  await waitFor(() => expect(savePreferencesMock).toHaveBeenCalledTimes(2));
  await waitFor(() => expect(screen.getByRole("status", { name: "Estado do salvamento" })).toHaveTextContent('"persistedRevision":2'));
  const recoveredState = screen.getByRole("status", { name: "Estado do salvamento" });
  expect(recoveredState).not.toHaveTextContent("Não foi possível salvar as preferências");
  expect(recoveredState).not.toHaveTextContent("failedRevision");
  expect(savePreferencesMock.mock.calls[1]?.[0]).toMatchObject({
    lastReportDirectory: "C:/Reports/retry",
    engineModel: "retry-model",
  });
  expect(JSON.stringify(savePreferencesMock.mock.calls[1]?.[0])).not.toMatch(/roots|scanJsonl|outputDir|gameTm|globalTm|token|authorization/i);
});

test("hides the Windows extended-length prefix that leaks from canonicalized paths", () => {
  expect(toDisplayPath("\\\\?\\C:\\Users\\kinga\\Documentos\\scan.jsonl"))
    .toBe("C:\\Users\\kinga\\Documentos\\scan.jsonl");
});

test("keeps a UNC path pointing at the network when the prefix is removed", () => {
  // Cortar so os 4 primeiros caracteres deixaria "UNC\\servidor", que nao
  // aponta para lugar nenhum.
  expect(toDisplayPath("\\\\?\\UNC\\servidor\\compartilhamento\\scan.jsonl"))
    .toBe("\\\\servidor\\compartilhamento\\scan.jsonl");
});

test("leaves an ordinary path untouched", () => {
  expect(toDisplayPath("C:\\Jogos\\Lulumachi")).toBe("C:\\Jogos\\Lulumachi");
  expect(toDisplayPath("/home/user/scan.jsonl")).toBe("/home/user/scan.jsonl");
});

test("strips the prefix from the scan path that opens the translate stage", () => {
  const state = workflowReducer(initialWorkflowState, {
    type: "scanCompleted",
    scanJsonl: "\\\\?\\C:\\Projetos\\Lulumachi\\scan.jsonl",
  });

  expect(state.translate.scanJsonl).toBe("C:\\Projetos\\Lulumachi\\scan.jsonl");
  expect(state.translate.outputDir).toBe("C:\\Projetos\\Lulumachi\\traduzido");
});
