import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import type { JobEventHandler } from "./ipc/client";
import type { ApplySummary, JobEvent, PersistenceHydration, ReviewPage } from "./domain/contracts";
import App from "./App";

const mocks = vi.hoisted(() => ({
  open: vi.fn(),
  detectAdapter: vi.fn(),
  startScan: vi.fn(),
  startTranslation: vi.fn(),
  startNoTokens: vi.fn(),
  startLowCost: vi.fn(),
  startSelectedRetry: vi.fn(),
  loadReview: vi.fn(),
  previewArtifact: vi.fn(),
  prepareApply: vi.fn(),
  confirmApply: vi.fn(),
  applyTranslation: vi.fn(),
  latestManifestArtifact: vi.fn(),
  prepareRestore: vi.fn(),
  confirmRestore: vi.fn(),
  restoreBackup: vi.fn(),
  cancelJob: vi.fn(),
  loadPersistedState: vi.fn(),
  loadJobHistory: vi.fn(),
  savePreferences: vi.fn(),
}));

vi.mock("@tauri-apps/api/core", () => ({ isTauri: () => true }));
vi.mock("@tauri-apps/plugin-dialog", () => ({ open: mocks.open }));
vi.mock("./ipc/client", () => ({
  AppError: class AppError extends Error {},
  applyTranslation: mocks.applyTranslation,
  cancelJob: mocks.cancelJob,
  confirmApply: mocks.confirmApply,
  confirmRestore: mocks.confirmRestore,
  detectAdapter: mocks.detectAdapter,
  latestManifestArtifact: mocks.latestManifestArtifact,
  loadJobHistory: mocks.loadJobHistory,
  loadPersistedState: mocks.loadPersistedState,
  loadReview: mocks.loadReview,
  prepareApply: mocks.prepareApply,
  prepareRestore: mocks.prepareRestore,
  previewArtifact: mocks.previewArtifact,
  restoreBackup: mocks.restoreBackup,
  savePreferences: mocks.savePreferences,
  startLowCost: mocks.startLowCost,
  startNoTokens: mocks.startNoTokens,
  startScan: mocks.startScan,
  startSelectedRetry: mocks.startSelectedRetry,
  startTranslation: mocks.startTranslation,
}));

const hydration: PersistenceHydration = {
  schemaVersion: 1,
  preferences: {
    lastReportDirectory: "C:/Managed/game-1",
    engineUrl: "http://127.0.0.1:11434",
    engineModel: "qwen2.5",
    scanPreset: "jogaveis",
    maxFileMb: 32,
    scanContext: 2,
    scanBatchSize: 16,
    dedupe: true,
    skipPluginJs: true,
    translationMode: "noTokens",
    chunkSize: 8,
    lowCostThreshold: 0.75,
  },
  recentProjects: [{ projectId: "game-1", projectDirectory: "C:/Managed/game-1" }],
};

const reviewPage: ReviewPage = {
  rows: [
    { itemId: "R-1", status: "needs_review", file: "game/script.rpy", line: "7", source: "Olá", translated: "Hello", notes: "contexto" },
    { itemId: "R-2", status: "llm", file: "game/menu.rpy", line: "11", source: "Sair", translated: "Exit", notes: "" },
  ],
  counts: { tmHit: 0, llm: 1, pending: 0, needsReview: 1, failed: 0, skip: 0 },
  total: 2,
  page: 0,
  pageSize: 25,
  totalPages: 1,
  reportArtifactId: "artifact-review-game-1",
};

const applySummary: ApplySummary = {
  translatedDir: "C:/Managed/game-1/translated",
  gameRoot: "C:/Games/game-1",
  manifestPath: "C:/Managed/game-1/manifests/applied.json",
  affectedFiles: [{ artifactId: "artifact-script", relativePath: "game/script.rpy", sha256: "abc123" }],
  summaryHash: "sealed-summary-1",
  confirmationToken: "single-use-confirmation",
};

beforeEach(() => {
  vi.clearAllMocks();
  mocks.loadPersistedState.mockResolvedValue(hydration);
  mocks.loadJobHistory.mockResolvedValue({
    entries: [{ jobId: "older-terminal-job", operation: "scan", outcome: "succeeded", exitCode: 0, interrupted: false, recordedAtUnixMs: 1, artifactIds: ["artifact-old"] }],
    total: 1,
    page: 0,
    pageSize: 25,
    totalPages: 1,
  });
  mocks.detectAdapter.mockResolvedValue({ engine: "renpy", adapter: "RenPyAdapter", metadata: {} });
  mocks.startScan.mockResolvedValue("scan-job-1");
  mocks.startNoTokens.mockResolvedValue("no-tokens-job-1");
  mocks.startSelectedRetry.mockResolvedValue("retry-job-1");
  mocks.loadReview.mockResolvedValue(reviewPage);
  mocks.prepareApply.mockResolvedValue(applySummary);
  mocks.savePreferences.mockResolvedValue(hydration);
});

test("runs the managed no-tokens review path through a sealed apply summary without free write inputs", async () => {
  let scanEvents: JobEventHandler | undefined;
  let noTokensEvents: JobEventHandler | undefined;
  let retryEvents: JobEventHandler | undefined;
  mocks.open
    .mockResolvedValueOnce("C:/Games/game-1")
    .mockResolvedValueOnce("C:/Managed/game-1")
    .mockResolvedValueOnce("C:/Managed/game-1/translated");
  mocks.startScan.mockImplementation(async (_request, onEvent: JobEventHandler) => {
    scanEvents = onEvent;
    return "scan-job-1";
  });
  mocks.startNoTokens.mockImplementation(async (_request, onEvent: JobEventHandler) => {
    noTokensEvents = onEvent;
    return "no-tokens-job-1";
  });
  mocks.startSelectedRetry.mockImplementation(async (_request, onEvent: JobEventHandler) => {
    retryEvents = onEvent;
    return "retry-job-1";
  });

  render(<App />);

  await waitFor(() => expect(mocks.loadPersistedState).toHaveBeenCalledOnce());
  expect(mocks.loadJobHistory).toHaveBeenCalledWith({ page: 0, pageSize: 25 });
  expect(screen.getByLabelText("Pastas de jogo")).toHaveAttribute("readonly");
  expect(screen.getByLabelText("Destino do relatório")).toHaveAttribute("readonly");

  fireEvent.click(screen.getByRole("button", { name: "Adicionar pasta de jogo" }));
  await screen.findByText("Adapter: RenPyAdapter");
  fireEvent.click(screen.getByRole("button", { name: "Selecionar destino do relatório" }));
  fireEvent.click(screen.getByRole("button", { name: "Iniciar varredura" }));
  await waitFor(() => expect(scanEvents).toBeDefined());

  await act(async () => {
    scanEvents?.({ event: "artifact", jobId: "scan-job-1", kind: "scan", path: "C:/Managed/game-1/scan.jsonl" } as JobEvent);
    scanEvents?.({ event: "finished", jobId: "scan-job-1", outcome: "succeeded", exitCode: 0 } as JobEvent);
  });

  expect(await screen.findByRole("heading", { name: "Traduzir" })).toBeInTheDocument();
  expect(screen.getByRole("radio", { name: /Sem tokens/i })).toBeChecked();
  expect(screen.getByLabelText("Pasta de saída")).toHaveAttribute("readonly");
  fireEvent.click(screen.getByRole("button", { name: "Selecionar pasta de saída" }));
  await waitFor(() => expect(screen.getByLabelText("Pasta de saída")).toHaveValue("C:/Managed/game-1/translated"));
  fireEvent.click(screen.getByRole("button", { name: "Iniciar tradução" }));
  await waitFor(() => expect(noTokensEvents).toBeDefined());

  expect(mocks.startScan.mock.calls[0]?.[0]).toEqual({
    roots: ["C:/Games/game-1"],
    outputBase: "C:/Managed/game-1",
    maxFileMb: 32,
    scanOptions: {
      extensions: [],
      context: 2,
      batchSize: 16,
      dedupe: true,
      skipPluginJs: true,
    },
  });
  expect(mocks.startNoTokens.mock.calls[0]?.[0]).toEqual({
    scanJsonl: "C:/Managed/game-1/scan.jsonl",
    outputDir: "C:/Managed/game-1/translated",
    engineName: "auto",
  });
  expect(JSON.stringify([mocks.startScan.mock.calls[0]?.[0], mocks.startNoTokens.mock.calls[0]?.[0]])).not.toMatch(
    /confirmation|authorization|write|force|i-approve/i,
  );

  await act(async () => {
    noTokensEvents?.({ event: "finished", jobId: "no-tokens-job-1", outcome: "needs_review", exitCode: 2 } as JobEvent);
  });

  expect(await screen.findByRole("table", { name: "Itens para revisão" })).toBeInTheDocument();
  expect(mocks.loadReview).toHaveBeenCalledWith({
    projectId: "game-1",
    sortBy: "itemId",
    sortDirection: "ascending",
    page: 0,
    pageSize: 25,
  });

  fireEvent.change(screen.getByLabelText("Filtrar por status"), { target: { value: "needs_review" } });
  await waitFor(() => expect(mocks.loadReview).toHaveBeenLastCalledWith({
    projectId: "game-1",
    status: "needs_review",
    sortBy: "itemId",
    sortDirection: "ascending",
    page: 0,
    pageSize: 25,
  }));
  fireEvent.click(screen.getByRole("checkbox", { name: "Selecionar item R-1" }));
  fireEvent.click(screen.getByRole("button", { name: "Repetir 1 item selecionado" }));
  await waitFor(() => expect(retryEvents).toBeDefined());
  expect(mocks.startSelectedRetry).toHaveBeenCalledWith({
    projectId: "game-1",
    reportArtifactId: "artifact-review-game-1",
    itemIds: ["R-1"],
  }, expect.any(Function));
  expect(JSON.stringify(mocks.startSelectedRetry.mock.calls[0]?.[0])).not.toMatch(/path|scanJsonl|outputDir|[A-Z]:\\/i);

  await act(async () => {
    retryEvents?.({ event: "finished", jobId: "retry-job-1", outcome: "succeeded", exitCode: 0 } as JobEvent);
  });
  await waitFor(() => expect(screen.getByRole("button", { name: /Aplicar.*Concluída/ })).toBeEnabled());
  fireEvent.click(screen.getByRole("button", { name: /Aplicar.*Concluída/ }));
  expect(await screen.findByRole("heading", { name: "Aplicar e restaurar" })).toBeInTheDocument();

  const applyTrigger = screen.getByRole("button", { name: "Revisar aplicação" });
  fireEvent.click(applyTrigger);
  const dialog = await screen.findByRole("dialog", { name: "Revisar aplicação da tradução" });
  expect(dialog).toHaveTextContent("sealed-summary-1");
  expect(dialog.contains(document.activeElement)).toBe(true);
  expect(mocks.prepareApply).toHaveBeenCalledWith({ reportArtifactId: "artifact-review-game-1" });
  expect(mocks.latestManifestArtifact).not.toHaveBeenCalled();
  expect(mocks.prepareRestore).not.toHaveBeenCalled();

  fireEvent.click(within(dialog).getByRole("button", { name: "Voltar" }));
  await waitFor(() => expect(applyTrigger).toHaveFocus());
});
