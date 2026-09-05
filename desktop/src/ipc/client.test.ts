import { Channel, invoke } from "@tauri-apps/api/core";
import type { LowCostRequest, NoTokensRequest } from "../domain/contracts";
import {
  AppError,
  applyTranslation,
  cancelJob,
  detectAdapter,
  confirmApply,
  confirmRestore,
  importTm,
  latestManifestArtifact,
  linkExistingTranslation,
  loadJobHistory,
  loadPersistedState,
  loadReview,
  openArtifact,
  previewArtifact,
  prepareApply,
  prepareRestore,
  registerRecentProject,
  restoreBackup,
  savePreferences,
  startLowCost,
  startNoTokens,
  startReapplyReport,
  startSelectedRetry,
  startScan,
  startTranslation,
} from "./client";

vi.mock("@tauri-apps/api/core", () => ({
  Channel: class {
    onmessage: ((message: unknown) => void) | null = null;
  },
  invoke: vi.fn(),
}));

const invokeMock = vi.mocked(invoke);

beforeEach(() => {
  invokeMock.mockReset();
});

test("starts a scan with its typed payload and delivers job events through a channel", async () => {
  invokeMock.mockResolvedValue("job-10");
  const events: string[] = [];

  const jobId = await startScan(
    { roots: ["C:/Games/example"], outputBase: "C:/Reports/example", maxFileMb: 64 },
    (event) => events.push(event.event),
  );

  expect(jobId).toBe("job-10");
  expect(invokeMock).toHaveBeenCalledWith(
    "start_scan",
    expect.objectContaining({
      request: { roots: ["C:/Games/example"], outputBase: "C:/Reports/example", maxFileMb: 64 },
      channel: expect.any(Channel),
    }),
  );
  const channel = invokeMock.mock.calls[0]?.[1] as { channel: Channel<{ event: string }> };
  channel.channel.onmessage?.({ event: "started" });
  expect(events).toEqual(["started"]);
});

test("starts no-tokens with a managed project response", async () => {
  invokeMock.mockResolvedValue({ jobId: "job-11", projectId: "game-1" });
  const onEvent = () => undefined;

  await expect(
    startNoTokens({ scanJsonl: "scan.jsonl", outputDir: "out", engineName: "renpy" }, onEvent),
  ).resolves.toEqual({ jobId: "job-11", projectId: "game-1" });

  expect(invokeMock).toHaveBeenCalledWith("start_no_tokens", {
    request: { scanJsonl: "scan.jsonl", outputDir: "out", engineName: "renpy" },
    channel: expect.any(Channel),
  });
});

test("strips free translation-memory paths from translation IPC payloads", async () => {
  invokeMock.mockResolvedValue("job-managed-memory");
  const onEvent = () => undefined;

  await startNoTokens({
    scanJsonl: "scan.jsonl",
    outputDir: "out",
    engineName: "renpy",
    gameTm: "C:/frontend-controlled/game.jsonl",
    globalTm: "C:/frontend-controlled/global.jsonl",
  } as NoTokensRequest & { gameTm: string; globalTm: string }, onEvent);
  await startLowCost({
    scanJsonl: "scan.jsonl",
    outputDir: "out",
    chunkSize: 8,
    threshold: 5,
    gameTm: "C:/frontend-controlled/game.jsonl",
    globalTm: "C:/frontend-controlled/global.jsonl",
  } as LowCostRequest & { gameTm: string; globalTm: string }, onEvent);

  for (const [, payload] of invokeMock.mock.calls) {
    expect(JSON.stringify(payload)).not.toMatch(/gameTm|globalTm|frontend-controlled/i);
  }
});

test("links only the selected translated directory and optional managed scan", async () => {
  invokeMock.mockResolvedValue({ projectId: "game-1", reportArtifactId: "artifact-1" });

  await expect(linkExistingTranslation({
    translatedDir: "C:/Managed/game-1/traduzido",
    scanJsonl: "C:/Managed/game-1/scan/scan.jsonl",
  })).resolves.toEqual({ projectId: "game-1", reportArtifactId: "artifact-1" });

  expect(invokeMock).toHaveBeenCalledWith("link_existing_translation", {
    request: {
      translatedDir: "C:/Managed/game-1/traduzido",
      scanJsonl: "C:/Managed/game-1/scan/scan.jsonl",
    },
  });
});

test("converts Tauri failures into a user-safe error and logs technical details", async () => {
  invokeMock.mockRejectedValue("sidecar process exited with code 1");
  const log = vi.spyOn(console, "error").mockImplementation(() => undefined);

  const failure = await startTranslation(
    { scanJsonl: "C:/Reports/example/scan.jsonl", outputDir: "C:/Reports/example/output", mode: "translate", chunkSize: 8 },
    () => undefined,
  ).catch((error: unknown) => error);

  expect(failure).toBeInstanceOf(AppError);
  expect(failure).toMatchObject({ message: "Não foi possível concluir a operação." });
  expect(failure).not.toHaveProperty("details");
  expect(log).toHaveBeenCalledWith("Tauri IPC error", "sidecar process exited with code 1");
  log.mockRestore();
});

test("preserves a typed safe validation issue from Tauri rejections", async () => {
  invokeMock.mockRejectedValue({
    message: "A autorização não foi concluída.",
    validationIssue: {
      fileIdentifier: "txt/story.txt",
      rule: "o backup congelado não corresponde mais ao hash selado",
      nextAction: "Feche este diálogo e gere um novo resumo de restauração.",
    },
  });

  const failure = await restoreBackup("restore-1", () => undefined).catch((error: unknown) => error);

  expect(failure).toBeInstanceOf(AppError);
  expect(failure).toMatchObject({
    message: "A autorização não foi concluída.",
    validationIssue: {
      fileIdentifier: "txt/story.txt",
      rule: "o backup congelado não corresponde mais ao hash selado",
      nextAction: "Feche este diálogo e gere um novo resumo de restauração.",
    },
  });
});

test("exposes one typed call for every remaining approved command", async () => {
  invokeMock.mockResolvedValue(undefined);
  const onEvent = () => undefined;

  await startSelectedRetry(
    { projectId: "game-1", reportArtifactId: "artifact-7", itemIds: ["2", "9"] },
    onEvent,
  );
  await startReapplyReport({ projectId: "game-1", reportArtifactId: "artifact-7" }, onEvent);
  await startNoTokens({ scanJsonl: "scan.jsonl", outputDir: "out", engineName: "renpy" }, onEvent);
  await startLowCost({ scanJsonl: "scan.jsonl", outputDir: "out", chunkSize: 8, threshold: 5 }, onEvent);
  await cancelJob("job-11");
  await loadReview({ projectId: "game-1", sortBy: "itemId", sortDirection: "ascending", page: 0, pageSize: 25 });
  await prepareApply({ reportArtifactId: "report-registered-1" });
  await confirmApply({ confirmationToken: "confirm-1", summaryHash: "hash-1" });
  await applyTranslation("apply-1", onEvent);
  await prepareRestore({ manifestArtifactId: "manifest-1" });
  await confirmRestore({ confirmationToken: "confirm-2", summaryHash: "hash-2" });
  await restoreBackup("restore-1", onEvent);
  await latestManifestArtifact();
  await previewArtifact("artifact-2");
  await openArtifact("artifact-1");
  await importTm({ source: "memory.jsonl" });

  expect(invokeMock.mock.calls.map(([command]) => command)).toEqual([
    "start_selected_retry",
    "start_reapply_report",
    "start_no_tokens",
    "start_low_cost",
    "cancel_job",
    "load_review",
    "prepare_apply",
    "confirm_apply",
    "apply_translation",
    "prepare_restore",
    "confirm_restore",
    "restore_backup",
    "latest_manifest_artifact",
    "preview_artifact",
    "open_artifact",
    "import_tm",
  ]);
  expect(invokeMock.mock.calls[4]?.[1]).toEqual({ jobId: "job-11" });
  expect(invokeMock.mock.calls[0]?.[1]).toEqual({
    request: {
      projectId: "game-1",
      reportArtifactId: "artifact-7",
      itemIds: ["2", "9"],
    },
    channel: expect.any(Channel),
  });
  expect(JSON.stringify(invokeMock.mock.calls[0]?.[1])).not.toMatch(
    /scanJsonl|outputDir|iApproveWriteGameFiles/i,
  );
  expect(invokeMock.mock.calls[6]?.[1]).toEqual({ request: { reportArtifactId: "report-registered-1" } });
  expect(JSON.stringify(invokeMock.mock.calls[6]?.[1])).not.toMatch(
    /translatedDir|gameRoot|path|iApproveWriteGameFiles/i,
  );
  expect(invokeMock.mock.calls[7]?.[1]).toEqual({ request: { confirmationToken: "confirm-1", summaryHash: "hash-1" } });
  expect(invokeMock.mock.calls[12]?.[1]).toBeUndefined();
  expect(invokeMock.mock.calls[13]?.[1]).toEqual({ artifactId: "artifact-2" });
  expect(invokeMock.mock.calls[14]?.[1]).toEqual({ artifactId: "artifact-1" });
  for (const index of [0, 1, 2, 3, 8, 11]) {
    expect(invokeMock.mock.calls[index]?.[1]).toEqual(expect.objectContaining({ channel: expect.any(Channel) }));
  }
});

test("detects an adapter through its dedicated typed command", async () => {
  invokeMock.mockResolvedValue({ engine: "renpy", adapter: "renpy", metadata: { rpy_count: 1 } });

  await expect(detectAdapter("C:/Games/example")).resolves.toEqual({
    engine: "renpy",
    adapter: "renpy",
    metadata: { rpy_count: 1 },
  });

  expect(invokeMock).toHaveBeenCalledWith("detect_adapter", { root: "C:/Games/example" });
});

test("loads only the bounded persisted hydration snapshot", async () => {
  const snapshot = {
    schemaVersion: 1,
    preferences: {
      lastReportDirectory: "C:/Reports",
      engineUrl: "http://localhost:11434",
      engineModel: "qwen2.5",
      scanPreset: "completo",
      maxFileMb: 64,
      scanContext: 3,
      scanBatchSize: 16,
      dedupe: true,
      skipPluginJs: true,
      translationMode: "noTokens" as const,
      chunkSize: 12,
      lowCostThreshold: 0.75,
    },
    recentProjects: [{ projectId: "game-1", projectDirectory: "C:/Projects/game-1" }],
  };
  invokeMock.mockResolvedValue(snapshot);

  await expect(loadPersistedState()).resolves.toEqual(snapshot);

  expect(invokeMock).toHaveBeenCalledWith("load_persisted_state");
});

test("requests job history with explicit bounded pagination", async () => {
  invokeMock.mockResolvedValue({ entries: [], total: 0, page: 2, pageSize: 25, totalPages: 0 });

  await loadJobHistory({ page: 2, pageSize: 25 });

  expect(invokeMock).toHaveBeenCalledWith("load_job_history", {
    request: { page: 2, pageSize: 25 },
  });
});

test("saves only the typed safe preference DTO", async () => {
  const preferences = {
    lastReportDirectory: null,
    engineUrl: "http://localhost:11434",
    engineModel: "",
    scanPreset: "completo",
    maxFileMb: 64,
    scanContext: 2,
    scanBatchSize: 16,
    dedupe: true,
    skipPluginJs: true,
    translationMode: "translate" as const,
    chunkSize: 16,
    lowCostThreshold: 0.8,
  };
  invokeMock.mockResolvedValue({ schemaVersion: 1, preferences, recentProjects: [] });

  await savePreferences(preferences);

  expect(invokeMock).toHaveBeenCalledWith("save_preferences", { preferences });
  expect(JSON.stringify(invokeMock.mock.calls[0]?.[1])).not.toMatch(/token|authorization|approve/i);
});

test("registers a recent project through its managed reference", async () => {
  const project = { projectId: "game-1", projectDirectory: "C:/Projects/game-1" };
  invokeMock.mockResolvedValue(undefined);

  await registerRecentProject(project);

  expect(invokeMock).toHaveBeenCalledWith("register_recent_project", { project });
});
