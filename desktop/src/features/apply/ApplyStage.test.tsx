import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useEffect, type ReactNode } from "react";
import type { ApplySummary, JobEvent, RestoreSummary } from "../../domain/contracts";
import {
  AppError,
  applyTranslation,
  confirmApply,
  confirmRestore,
  latestManifestArtifact,
  prepareApply,
  prepareRestore,
  restoreBackup,
} from "../../ipc/client";
import { useWorkflow, WorkflowProvider } from "../../state/workflow";
import { ApplyStage } from "./ApplyStage";

vi.mock("../../ipc/client", async () => ({
  ...(await vi.importActual<typeof import("../../ipc/client")>("../../ipc/client")),
  applyTranslation: vi.fn(),
  confirmApply: vi.fn(),
  confirmRestore: vi.fn(),
  latestManifestArtifact: vi.fn(),
  loadJobHistory: vi.fn(),
  loadPersistedState: vi.fn(),
  prepareApply: vi.fn(),
  prepareRestore: vi.fn(),
  restoreBackup: vi.fn(),
  savePreferences: vi.fn(),
}));

const prepareApplyMock = vi.mocked(prepareApply);
const confirmApplyMock = vi.mocked(confirmApply);
const applyTranslationMock = vi.mocked(applyTranslation);
const latestManifestArtifactMock = vi.mocked(latestManifestArtifact);
const prepareRestoreMock = vi.mocked(prepareRestore);
const confirmRestoreMock = vi.mocked(confirmRestore);
const restoreBackupMock = vi.mocked(restoreBackup);

const applySummary: ApplySummary = {
  translatedDir: "C:/Managed/game-1/translated",
  gameRoot: "C:/Games/game-1",
  manifestPath: "C:/Managed/.apply-snapshots/snapshot-1/applied_manifest.json",
  affectedFiles: [
    { artifactId: "artifact-script", relativePath: "game/script.rpy", sha256: "file-hash-1" },
    { artifactId: "artifact-ui", relativePath: "game/ui.rpy", sha256: "file-hash-2" },
  ],
  summaryHash: "apply-summary-hash",
  confirmationToken: "confirm-apply-once",
};

const restoreSummary: RestoreSummary = {
  manifestArtifactId: "manifest-registered-1",
  manifestPath: "C:/Managed/game-1/manifests/applied_manifest.json",
  gameRoot: "C:/Games/game-1",
  entryCount: 2,
  summaryHash: "restore-summary-hash",
  confirmationToken: "confirm-restore-once",
};

function SeedWorkflow({ children }: { children: ReactNode }) {
  const { state, dispatch } = useWorkflow();

  useEffect(() => {
    dispatch({
      type: "formConfigured",
      prepare: {
        roots: ["C:/Games/game-1", "C:/Games/game-2"],
        outputBase: "C:/Managed/game-1",
        maxFileMb: 64,
        scanPreset: "completo",
        scanOptions: {
          extensions: [".rpy"],
          context: 2,
          batchSize: 16,
          dedupe: true,
          skipPluginJs: true,
        },
      },
      translate: {
        ...state.translate,
        scanJsonl: "C:/Managed/game-1/scan.jsonl",
        outputDir: "C:/Managed/game-1/translated",
      },
    });
    dispatch({
      type: "reviewLoaded",
      projectId: "game-1",
      reportArtifactId: "report-registered-1",
    });
  // This fixture initializes the real reducer exactly once.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dispatch]);

  return state.translate.outputDir ? children : null;
}

function renderStage() {
  return render(
    <WorkflowProvider hydrateOnMount={false}>
      <SeedWorkflow>
        <ApplyStage />
      </SeedWorkflow>
    </WorkflowProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  prepareApplyMock.mockResolvedValue(applySummary);
  confirmApplyMock.mockResolvedValue({ authorizationToken: "authorize-apply-once" });
  applyTranslationMock.mockResolvedValue("apply-job-1");
  latestManifestArtifactMock.mockResolvedValue("manifest-registered-1");
  prepareRestoreMock.mockResolvedValue(restoreSummary);
  confirmRestoreMock.mockResolvedValue({ authorizationToken: "authorize-restore-once" });
  restoreBackupMock.mockResolvedValue("restore-job-1");
});

async function openApplyConfirmation() {
  fireEvent.click(await screen.findByRole("button", { name: "Revisar aplicação" }));
  const reviewDialog = await screen.findByRole("dialog", { name: "Revisar aplicação da tradução" });
  fireEvent.click(within(reviewDialog).getByRole("button", { name: "Confirmar destino" }));
  return screen.findByRole("dialog", { name: "Confirmar destino da aplicação" });
}

async function openRestoreConfirmation() {
  fireEvent.click(await screen.findByRole("button", { name: "Revisar restauração" }));
  const reviewDialog = await screen.findByRole("dialog", { name: "Revisar restauração do backup" });
  fireEvent.click(within(reviewDialog).getByRole("button", { name: "Confirmar restauração" }));
  return screen.findByRole("dialog", { name: "Confirmar destino da restauração" });
}

test("identifies the sealed manifest as authoritative in both apply dialogs", async () => {
  renderStage();

  fireEvent.click(await screen.findByRole("button", { name: "Revisar aplicação" }));
  const reviewDialog = await screen.findByRole("dialog", { name: "Revisar aplicação da tradução" });
  expect(reviewDialog).toHaveTextContent("Manifesto autoritativo");
  expect(reviewDialog).toHaveTextContent(applySummary.manifestPath);
  expect(reviewDialog).not.toHaveTextContent("Manifesto previsto");

  fireEvent.click(within(reviewDialog).getByRole("button", { name: "Confirmar destino" }));
  const confirmDialog = await screen.findByRole("dialog", { name: "Confirmar destino da aplicação" });
  expect(confirmDialog).toHaveTextContent("Manifesto autoritativo");
  expect(confirmDialog).toHaveTextContent(applySummary.manifestPath);
});

test("shows both apply dialogs and spawns with one opaque authorization token only", async () => {
  renderStage();

  fireEvent.click(await screen.findByRole("button", { name: "Revisar aplicação" }));
  const reviewDialog = await screen.findByRole("dialog", { name: "Revisar aplicação da tradução" });
  expect(reviewDialog).toHaveTextContent("C:/Managed/game-1/translated");
  expect(reviewDialog).toHaveTextContent("C:/Games/game-1");
  expect(reviewDialog).toHaveTextContent("apply-summary-hash");
  expect(reviewDialog).toHaveTextContent("game/script.rpy");
  fireEvent.click(within(reviewDialog).getByRole("button", { name: "Confirmar destino" }));
  const confirmDialog = await screen.findByRole("dialog", { name: "Confirmar destino da aplicação" });
  expect(confirmDialog).toHaveTextContent("C:/Managed/game-1/translated");
  expect(confirmDialog).toHaveTextContent("C:/Games/game-1");
  expect(confirmDialog).toHaveTextContent("apply-summary-hash");
  expect(confirmDialog).toHaveTextContent("game/script.rpy");

  const destinationConfirmation = within(confirmDialog).getByRole("checkbox", {
    name: /Confirmo que o destino é C:\/Games\/game-1/,
  });
  fireEvent.click(destinationConfirmation);
  fireEvent.click(within(confirmDialog).getByRole("button", { name: "Aplicar tradução" }));

  await waitFor(() => expect(applyTranslationMock).toHaveBeenCalledOnce());
  expect(prepareApplyMock).toHaveBeenCalledWith({
    reportArtifactId: "report-registered-1",
  });
  expect(confirmApplyMock).toHaveBeenCalledWith({
    confirmationToken: "confirm-apply-once",
    summaryHash: "apply-summary-hash",
  });
  expect(applyTranslationMock.mock.calls[0]?.[0]).toBe("authorize-apply-once");
  expect(JSON.stringify(applyTranslationMock.mock.calls[0]?.slice(0, 1))).not.toMatch(
    /manifest|gameRoot|translatedDir|i-approve-write-game-files/i,
  );
  expect(await screen.findByText(/Job apply-job-1/)).toBeInTheDocument();
});

test("shows both restore dialogs and resolves only the latest registered manifest", async () => {
  renderStage();

  fireEvent.click(await screen.findByRole("button", { name: "Revisar restauração" }));
  const reviewDialog = await screen.findByRole("dialog", { name: "Revisar restauração do backup" });
  expect(reviewDialog).toHaveTextContent("manifest-registered-1");
  expect(reviewDialog).toHaveTextContent("C:/Games/game-1");
  expect(reviewDialog).toHaveTextContent("2 arquivos");
  expect(reviewDialog).toHaveTextContent("restore-summary-hash");
  fireEvent.click(within(reviewDialog).getByRole("button", { name: "Confirmar restauração" }));
  const confirmDialog = await screen.findByRole("dialog", { name: "Confirmar destino da restauração" });
  expect(confirmDialog).toHaveTextContent("manifest-registered-1");
  expect(confirmDialog).toHaveTextContent("2 arquivos");
  expect(confirmDialog).toHaveTextContent("restore-summary-hash");

  const targetConfirmation = within(confirmDialog).getByRole("checkbox");
  expect(targetConfirmation).toHaveAccessibleName("Confirmo que a restauração gravará em C:/Games/game-1");
  fireEvent.click(targetConfirmation);
  fireEvent.click(within(confirmDialog).getByRole("button", { name: "Restaurar backup" }));

  await waitFor(() => expect(restoreBackupMock).toHaveBeenCalledOnce());
  expect(latestManifestArtifactMock).toHaveBeenCalledOnce();
  expect(prepareRestoreMock).toHaveBeenCalledWith({ manifestArtifactId: "manifest-registered-1" });
  expect(confirmRestoreMock).toHaveBeenCalledWith({
    confirmationToken: "confirm-restore-once",
    summaryHash: "restore-summary-hash",
  });
  expect(restoreBackupMock.mock.calls[0]?.[0]).toBe("authorize-restore-once");
  expect(JSON.stringify(restoreBackupMock.mock.calls[0]?.slice(0, 1))).not.toMatch(
    /manifest|path|i-approve-write-game-files/i,
  );
});

test("keeps the apply dialog, selected destination and explicit confirmation after an error", async () => {
  confirmApplyMock.mockRejectedValueOnce(new Error("internal command details"));
  renderStage();

  const confirmDialog = await openApplyConfirmation();
  const destinationConfirmation = within(confirmDialog).getByRole("checkbox");
  fireEvent.click(destinationConfirmation);
  fireEvent.click(within(confirmDialog).getByRole("button", { name: "Aplicar tradução" }));

  expect(await within(confirmDialog).findByRole("alert")).toHaveTextContent(
    "A autorização não foi concluída. Volte e gere um novo resumo.",
  );
  expect(screen.getByRole("dialog", { name: "Confirmar destino da aplicação" })).toBeInTheDocument();
  expect(destinationConfirmation).toBeChecked();
  expect(screen.queryByText("internal command details")).not.toBeInTheDocument();
  expect(applyTranslationMock).not.toHaveBeenCalled();
});

test("cancels the second confirmation without consuming its token and returns focus", async () => {
  renderStage();

  const trigger = await screen.findByRole("button", { name: "Revisar aplicação" });
  const confirmDialog = await openApplyConfirmation();
  fireEvent.click(within(confirmDialog).getByRole("checkbox"));
  fireEvent.click(within(confirmDialog).getByRole("button", { name: "Voltar" }));

  await waitFor(() => expect(confirmDialog).not.toBeInTheDocument());
  expect(trigger).toHaveFocus();
  expect(confirmApplyMock).not.toHaveBeenCalled();
  expect(applyTranslationMock).not.toHaveBeenCalled();
});

test("submits a confirmation token at most once even under repeated activation", async () => {
  let releaseConfirmation: ((value: { authorizationToken: string }) => void) | undefined;
  confirmApplyMock.mockReturnValue(new Promise((resolve) => {
    releaseConfirmation = resolve;
  }));
  renderStage();

  const confirmDialog = await openApplyConfirmation();
  fireEvent.click(within(confirmDialog).getByRole("checkbox"));
  const submit = within(confirmDialog).getByRole("button", { name: "Aplicar tradução" });
  fireEvent.click(submit);
  fireEvent.click(submit);

  expect(confirmApplyMock).toHaveBeenCalledOnce();
  await waitFor(() => expect(submit).toBeDisabled());

  await act(async () => releaseConfirmation?.({ authorizationToken: "authorize-apply-once" }));
  await waitFor(() => expect(applyTranslationMock).toHaveBeenCalledOnce());
});

test("regenerates the sealed summary using only its registered report id", async () => {
  prepareApplyMock
    .mockResolvedValueOnce(applySummary)
    .mockResolvedValueOnce({
      ...applySummary,
      summaryHash: "apply-summary-hash-2",
      confirmationToken: "confirm-apply-twice",
    });
  renderStage();

  fireEvent.click(await screen.findByRole("button", { name: "Revisar aplicação" }));
  const firstDialog = await screen.findByRole("dialog", { name: "Revisar aplicação da tradução" });
  fireEvent.click(within(firstDialog).getByRole("button", { name: "Voltar" }));
  await waitFor(() => expect(firstDialog).not.toBeInTheDocument());

  fireEvent.click(screen.getByRole("button", { name: "Revisar aplicação" }));
  const secondDialog = await screen.findByRole("dialog", { name: "Revisar aplicação da tradução" });

  expect(secondDialog).toHaveTextContent("C:/Games/game-1");
  expect(secondDialog).toHaveTextContent("apply-summary-hash-2");
  expect(prepareApplyMock).toHaveBeenNthCalledWith(2, {
    reportArtifactId: "report-registered-1",
  });
});

test("reports the absence of an authorized manifest without opening restore dialogs", async () => {
  latestManifestArtifactMock.mockRejectedValueOnce(new Error("unknown artifact"));
  renderStage();

  const trigger = await screen.findByRole("button", { name: "Revisar restauração" });
  fireEvent.click(trigger);

  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Nenhum manifesto autorizado está disponível para restauração.",
  );
  expect(prepareRestoreMock).not.toHaveBeenCalled();
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  await waitFor(() => expect(trigger).toHaveFocus());
});

test("maps an invalid or tampered authorized manifest to a distinct safe action", async () => {
  prepareRestoreMock.mockRejectedValueOnce(new Error("manifest is not a valid JSON object"));
  renderStage();

  fireEvent.click(await screen.findByRole("button", { name: "Revisar restauração" }));

  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent(
    "O manifesto autorizado não pôde ser validado. Não restaure; execute uma nova aplicação para gerar outro manifesto.",
  );
  expect(alert).not.toHaveTextContent("Nenhum manifesto autorizado");
  expect(latestManifestArtifactMock).toHaveBeenCalledOnce();
  expect(prepareRestoreMock).toHaveBeenCalledWith({ manifestArtifactId: "manifest-registered-1" });
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

test("preserves the restore confirmation dialog and shows the safe validation issue", async () => {
  confirmRestoreMock.mockRejectedValueOnce(new AppError({
    message: "A autorização não foi concluída.",
    validationIssue: {
      fileIdentifier: "txt/story.txt",
      rule: "o backup congelado não corresponde mais ao hash selado",
      nextAction: "Feche este diálogo e gere um novo resumo de restauração.",
    },
  }));
  renderStage();

  const confirmDialog = await openRestoreConfirmation();
  fireEvent.click(within(confirmDialog).getByRole("checkbox"));
  fireEvent.click(within(confirmDialog).getByRole("button", { name: "Restaurar backup" }));

  expect(await within(confirmDialog).findByRole("alert")).toHaveTextContent(
    "Arquivo: txt/story.txt.",
  );
  expect(confirmDialog).toHaveTextContent(
    "Regra violada: o backup congelado não corresponde mais ao hash selado.",
  );
  expect(confirmDialog).toHaveTextContent(
    "Próxima ação: Feche este diálogo e gere um novo resumo de restauração.",
  );
  expect(confirmDialog).toBeInTheDocument();
  expect(confirmDialog).not.toHaveTextContent(/C:\/private|internal command/i);
  expect(restoreBackupMock).not.toHaveBeenCalled();
});

test("shows the worker reason when an apply fails, but never a machine path", async () => {
  renderStage();
  const confirmDialog = await openApplyConfirmation();
  fireEvent.click(within(confirmDialog).getByRole("checkbox"));
  fireEvent.click(within(confirmDialog).getByRole("button", { name: "Aplicar tradução" }));
  await waitFor(() => expect(applyTranslationMock).toHaveBeenCalledOnce());
  const onEvent = applyTranslationMock.mock.calls[0]?.[1];

  act(() => {
    onEvent?.({
      event: "error",
      jobId: "apply-job-1",
      message: "Snapshot aprovado possui arquivos extras ou ausentes.",
      exitCode: 2,
    } as JobEvent);
  });

  expect(await screen.findByText(/Snapshot aprovado possui arquivos extras/)).toBeInTheDocument();
  expect(screen.getByText(/artefatos auditáveis foram preservados/)).toBeInTheDocument();
});

test("keeps a machine path out of the apply failure message", async () => {
  renderStage();
  const confirmDialog = await openApplyConfirmation();
  fireEvent.click(within(confirmDialog).getByRole("checkbox"));
  fireEvent.click(within(confirmDialog).getByRole("button", { name: "Aplicar tradução" }));
  await waitFor(() => expect(applyTranslationMock).toHaveBeenCalledOnce());
  const onEvent = applyTranslationMock.mock.calls[0]?.[1];

  act(() => {
    onEvent?.({
      event: "error",
      jobId: "apply-job-1",
      message: "falhou em C:/private/Segredo/jogo/www/data/Map001.json",
      exitCode: 2,
    } as JobEvent);
  });

  expect(screen.getByText(/artefatos auditáveis foram preservados/)).toBeInTheDocument();
  expect(screen.queryByText(/private|Segredo/i)).not.toBeInTheDocument();
});

test("preserves job artifacts and outcome events on the apply stage", async () => {
  renderStage();
  const confirmDialog = await openApplyConfirmation();
  fireEvent.click(within(confirmDialog).getByRole("checkbox"));
  fireEvent.click(within(confirmDialog).getByRole("button", { name: "Aplicar tradução" }));
  await waitFor(() => expect(applyTranslationMock).toHaveBeenCalledOnce());

  const onEvent = applyTranslationMock.mock.calls[0]?.[1];
  act(() => {
    onEvent?.({ event: "artifact", jobId: "apply-job-1", kind: "manifest", path: "managed://manifest-1" } as JobEvent);
    onEvent?.({ event: "finished", jobId: "apply-job-1", outcome: "succeeded", exitCode: 0 } as JobEvent);
  });

  expect(screen.getByText(/Job apply-job-1/)).toHaveTextContent("concluído");
  expect(screen.getByText("managed://manifest-1")).toBeInTheDocument();
});
