import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useEffect } from "react";
import { beforeEach, expect, test, vi } from "vitest";
import type { JobEventHandler } from "../../ipc/client";
import type { JobEvent, ReviewPage } from "../../domain/contracts";
import { WorkflowProvider, useWorkflow } from "../../state/workflow";
import { ReviewStage } from "./ReviewStage";

const { linkExistingTranslationMock, loadReviewMock, openMock, previewArtifactMock, startReapplyReportMock, startSelectedRetryMock } = vi.hoisted(() => ({
  linkExistingTranslationMock: vi.fn(),
  loadReviewMock: vi.fn(),
  openMock: vi.fn(),
  previewArtifactMock: vi.fn(),
  startReapplyReportMock: vi.fn(),
  startSelectedRetryMock: vi.fn(),
}));

vi.mock("@tauri-apps/plugin-dialog", () => ({ open: openMock }));
vi.mock("../../ipc/client", () => ({
  linkExistingTranslation: linkExistingTranslationMock,
  loadReview: loadReviewMock,
  previewArtifact: previewArtifactMock,
  startReapplyReport: startReapplyReportMock,
  startSelectedRetry: startSelectedRetryMock,
}));

const firstPage: ReviewPage = {
  rows: [
    {
      itemId: "R-10",
      status: "failed",
      file: "dialogue/intro.rpy",
      line: "10",
      source: "Olá, {player}!",
      translated: "",
      notes: "Placeholder preservado",
    },
    {
      itemId: "R-2",
      status: "needs_review",
      file: "dialogue/intro.rpy",
      line: "2",
      source: "Escolha uma opção",
      translated: "Choose an option",
      notes: "Verificar contexto",
    },
    {
      itemId: "R-3",
      status: "llm",
      file: "menu.json",
      line: "7",
      source: "Continuar",
      translated: "Continue",
      notes: "",
    },
  ],
  counts: {
    tmHit: 12,
    llm: 8,
    pending: 4,
    needsReview: 3,
    failed: 2,
    skip: 1,
  },
  total: 28,
  page: 0,
  pageSize: 25,
  totalPages: 2,
  reportArtifactId: "artifact-report-7",
};

function SeededReview() {
  const { state, dispatch } = useWorkflow();
  useEffect(() => {
    dispatch({
      type: "reviewLoaded",
      projectId: "game-1",
      reportArtifactId: "artifact-report-7",
    });
  }, [dispatch]);
  return <><output aria-label="Relatório registrado atual">{state.review?.reportArtifactId ?? ""}</output><ReviewStage /></>;
}

function renderReview() {
  return render(
    <WorkflowProvider hydrateOnMount={false}>
      <SeededReview />
    </WorkflowProvider>,
  );
}

function renderUnseededReview() {
  return render(
    <WorkflowProvider hydrateOnMount={false}>
      <ReviewStage />
    </WorkflowProvider>,
  );
}

function CurrentReviewWithOlderHistory() {
  const { dispatch } = useWorkflow();
  useEffect(() => {
    dispatch({
      type: "persistenceHydrated",
      payload: {
        schemaVersion: 1,
        preferences: {
          lastReportDirectory: null,
          engineUrl: "http://localhost:11434",
          engineModel: "",
          scanPreset: "completo",
          maxFileMb: 64,
          scanContext: 2,
          scanBatchSize: 16,
          dedupe: true,
          skipPluginJs: true,
          translationMode: "translate",
          chunkSize: 16,
          lowCostThreshold: 0.8,
        },
        recentProjects: [{ projectId: "older-project", projectDirectory: "C:/Projects/older" }],
      },
    });
    dispatch({
      type: "reviewLoaded",
      projectId: "current-project",
      reportArtifactId: "artifact-current-report",
    });
  }, [dispatch]);
  return <ReviewStage />;
}

function renderCurrentReviewWithOlderHistory() {
  return render(
    <WorkflowProvider hydrateOnMount={false}>
      <CurrentReviewWithOlderHistory />
    </WorkflowProvider>,
  );
}

beforeEach(() => {
  linkExistingTranslationMock.mockReset();
  loadReviewMock.mockReset();
  openMock.mockReset();
  previewArtifactMock.mockReset();
  startReapplyReportMock.mockReset();
  startSelectedRetryMock.mockReset();
  linkExistingTranslationMock.mockResolvedValue({ projectId: "game-1", reportArtifactId: "artifact-report-7" });
  loadReviewMock.mockResolvedValue(firstPage);
  previewArtifactMock.mockResolvedValue({
    artifactId: "artifact-report-7",
    content: "item_id,status\nR-10,failed",
    truncated: false,
  });
  startSelectedRetryMock.mockResolvedValue("job-retry-1");
  startReapplyReportMock.mockResolvedValue("job-reapply-1");
});

test("shows global review counts and the semantic server page", async () => {
  renderReview();

  expect(await screen.findByRole("table", { name: "Itens para revisão" })).toBeInTheDocument();
  expect(screen.getByRole("list", { name: "Contadores da revisão" })).toHaveTextContent(
    "Memória12Motor local8Pendentes4Revisar3Falhas2Ignorados1",
  );
  expect(screen.getByRole("columnheader", { name: "Status" })).toBeInTheDocument();
  expect(screen.getByRole("cell", { name: "Linha 10" })).toHaveTextContent("10");
  expect(screen.getByText("Olá, {player}!")).toBeInTheDocument();
  expect(loadReviewMock).toHaveBeenCalledWith({
    projectId: "game-1",
    sortBy: "itemId",
    sortDirection: "ascending",
    page: 0,
    pageSize: 25,
  });
});

test("does not load a persisted recent project without a managed review pair", () => {
  renderUnseededReview();

  expect(screen.getByRole("status")).toHaveTextContent("Nenhum relatório gerenciado");
  expect(loadReviewMock).not.toHaveBeenCalled();
});

test("links an existing translated directory and loads its managed review", async () => {
  openMock.mockResolvedValue("C:/Managed/game-1/traduzido");
  renderUnseededReview();

  fireEvent.click(screen.getByRole("button", { name: "Selecionar pasta traduzido" }));
  await waitFor(() => expect(screen.getByLabelText("Pasta traduzida")).toHaveValue("C:/Managed/game-1/traduzido"));
  fireEvent.click(screen.getByRole("button", { name: "Vincular relatório para revisão" }));

  await waitFor(() => expect(linkExistingTranslationMock).toHaveBeenCalledWith({
    translatedDir: "C:/Managed/game-1/traduzido",
  }));
  expect(await screen.findByRole("table", { name: "Itens para revisão" })).toBeInTheDocument();
});

test("loads the managed current review instead of an older persisted project", async () => {
  renderCurrentReviewWithOlderHistory();

  await screen.findByRole("table", { name: "Itens para revisão" });
  expect(loadReviewMock).toHaveBeenCalledWith(expect.objectContaining({
    projectId: "current-project",
  }));
  expect(loadReviewMock).not.toHaveBeenCalledWith(expect.objectContaining({
    projectId: "older-project",
  }));
});

test("sends filtering, numeric line sorting and pagination to the backend", async () => {
  renderReview();
  await screen.findByRole("table", { name: "Itens para revisão" });

  fireEvent.change(screen.getByLabelText("Filtrar por status"), {
    target: { value: "failed" },
  });
  await waitFor(() => expect(loadReviewMock).toHaveBeenLastCalledWith({
    projectId: "game-1",
    status: "failed",
    sortBy: "itemId",
    sortDirection: "ascending",
    page: 0,
    pageSize: 25,
  }));

  fireEvent.click(screen.getByRole("button", { name: "Ordenar por linha" }));
  await waitFor(() => expect(loadReviewMock).toHaveBeenLastCalledWith(expect.objectContaining({
    sortBy: "line",
    sortDirection: "ascending",
    page: 0,
  })));
  fireEvent.click(screen.getByRole("button", { name: "Ordenar por linha, crescente" }));
  await waitFor(() => expect(loadReviewMock).toHaveBeenLastCalledWith(expect.objectContaining({
    sortBy: "line",
    sortDirection: "descending",
  })));

  const nextPage = screen.getByRole("button", { name: "Próxima página" });
  nextPage.focus();
  fireEvent.click(nextPage);
  await waitFor(() => expect(loadReviewMock).toHaveBeenLastCalledWith(expect.objectContaining({ page: 1 })));
  expect(nextPage).toHaveFocus();
});

test("retries only eligible selected rows with managed identifiers", async () => {
  renderReview();
  await screen.findByRole("table", { name: "Itens para revisão" });

  const failed = screen.getByRole("checkbox", { name: "Selecionar item R-10" });
  const needsReview = screen.getByRole("checkbox", { name: "Selecionar item R-2" });
  const completed = screen.getByRole("checkbox", { name: "Selecionar item R-3" });
  expect(completed).toBeDisabled();
  fireEvent.click(failed);
  fireEvent.click(needsReview);
  fireEvent.click(screen.getByRole("button", { name: "Repetir 2 itens selecionados" }));

  await waitFor(() => expect(startSelectedRetryMock).toHaveBeenCalledOnce());
  expect(startSelectedRetryMock.mock.calls[0]?.[0]).toEqual({
    projectId: "game-1",
    reportArtifactId: "artifact-report-7",
    itemIds: ["R-10", "R-2"],
  });
  expect(JSON.stringify(startSelectedRetryMock.mock.calls[0]?.[0])).not.toMatch(
    /path|scanJsonl|outputDir|[A-Z]:\\/i,
  );
});

test("reapplies saved translations without selecting rows or starting an engine retry", async () => {
  renderReview();
  await screen.findByRole("table", { name: "Itens para revisão" });

  fireEvent.click(screen.getByRole("button", { name: "Reaplicar traduções existentes" }));

  await waitFor(() => expect(startReapplyReportMock).toHaveBeenCalledOnce());
  expect(startReapplyReportMock.mock.calls[0]?.[0]).toEqual({
    projectId: "game-1",
    reportArtifactId: "artifact-report-7",
  });
  expect(startSelectedRetryMock).not.toHaveBeenCalled();
});

// O worker recusa nomeando o motivo — "o scan atual nao contem metadados
// para arquivos do relatorio: www/data/Map007.json, ..." — e essa e a unica
// frase que diz o que corrigir. A tela mostrava so "falhou" e descartava o
// resto, deixando o usuario sem saida.
test("shows the worker reason when a reapply fails instead of only saying it failed", async () => {
  startReapplyReportMock.mockImplementation(async (_request: unknown, onEvent: (event: JobEvent) => void) => {
    queueMicrotask(() => onEvent({
      event: "error",
      jobId: "job-reapply-1",
      message: "O scan atual nao contem metadados para arquivos do relatorio: www/data/Map007.json.",
      exitCode: 2,
    } as JobEvent));
    return "job-reapply-1";
  });
  renderReview();
  await screen.findByRole("table", { name: "Itens para revisão" });

  fireEvent.click(screen.getByRole("button", { name: "Reaplicar traduções existentes" }));

  const alert = await screen.findByText(/A reaplicação falhou/);
  expect(alert).toHaveTextContent("www/data/Map007.json");
  expect(alert).toHaveTextContent("O relatório anterior foi preservado.");
});

test("shows the worker reason when a retry fails instead of only saying it failed", async () => {
  startSelectedRetryMock.mockImplementation(async (_request: unknown, onEvent: (event: JobEvent) => void) => {
    queueMicrotask(() => onEvent({
      event: "error",
      jobId: "job-retry-1",
      message: "Raiz do jogo nao encontrada nas linhas do scan.",
      exitCode: 2,
    } as JobEvent));
    return "job-retry-1";
  });
  renderReview();
  await screen.findByRole("table", { name: "Itens para revisão" });
  fireEvent.click(screen.getByRole("checkbox", { name: "Selecionar item R-10" }));
  fireEvent.click(screen.getByRole("button", { name: /Repetir 1 item/ }));

  const alert = await screen.findByText(/A repetição falhou/);
  expect(alert).toHaveTextContent("Raiz do jogo nao encontrada");
});

test("selects failed items across all review pages before retrying them", async () => {
  const failedPageOne: ReviewPage = {
    ...firstPage,
    rows: [firstPage.rows[0]!],
    total: 2,
    page: 0,
    pageSize: 50,
    totalPages: 2,
  };
  const failedPageTwo: ReviewPage = {
    ...failedPageOne,
    rows: [{
      itemId: "R-77",
      status: "failed",
      file: "dialogue/finale.rpy",
      line: "77",
      source: "Até logo",
      translated: "",
      notes: "Falha isolada",
    }],
    page: 1,
  };
  loadReviewMock.mockImplementation((request) => Promise.resolve(
    request.status === "failed"
      ? request.page === 0 ? failedPageOne : failedPageTwo
      : firstPage,
  ));
  renderReview();
  await screen.findByRole("table", { name: "Itens para revisão" });

  fireEvent.click(screen.getByRole("button", { name: "Selecionar todas as falhas" }));

  await waitFor(() => expect(loadReviewMock).toHaveBeenCalledWith({
    projectId: "game-1",
    status: "failed",
    sortBy: "itemId",
    sortDirection: "ascending",
    page: 1,
    pageSize: 50,
  }));
  fireEvent.click(screen.getByRole("button", { name: "Repetir 2 itens selecionados" }));

  await waitFor(() => expect(startSelectedRetryMock).toHaveBeenCalledWith(expect.objectContaining({
    itemIds: ["R-10", "R-77"],
  }), expect.any(Function)));
});

test("preserves selection when the filter or page changes", async () => {
  renderReview();
  await screen.findByRole("table", { name: "Itens para revisão" });

  const firstSelection = screen.getByRole("checkbox", { name: "Selecionar item R-10" });
  fireEvent.click(firstSelection);
  expect(firstSelection).toBeChecked();
  let resolveFilter!: (page: ReviewPage) => void;
  loadReviewMock.mockImplementationOnce(() => new Promise<ReviewPage>((resolve) => {
    resolveFilter = resolve;
  }));
  fireEvent.change(screen.getByLabelText("Filtrar por status"), {
    target: { value: "failed" },
  });
  await screen.findByText("Atualizando itens da revisão…");
  expect(firstSelection).toBeChecked();
  await act(async () => resolveFilter(firstPage));
  await waitFor(() => expect(screen.queryByText("Atualizando itens da revisão…")).not.toBeInTheDocument());

  const nextPage = screen.getByRole("button", { name: "Próxima página" });
  let resolvePage!: (page: ReviewPage) => void;
  loadReviewMock.mockImplementationOnce(() => new Promise<ReviewPage>((resolve) => {
    resolvePage = resolve;
  }));
  fireEvent.click(nextPage);
  await screen.findByText("Atualizando itens da revisão…");
  expect(firstSelection).toBeChecked();
  await act(async () => resolvePage({ ...firstPage, page: 1 }));
  await waitFor(() => expect(screen.queryByText("Atualizando itens da revisão…")).not.toBeInTheDocument());
});

test("preserves selection and directs the next action when retry fails", async () => {
  startSelectedRetryMock.mockRejectedValue(new Error("internal command and path details"));
  renderReview();
  await screen.findByRole("table", { name: "Itens para revisão" });

  const selection = screen.getByRole("checkbox", { name: "Selecionar item R-10" });
  fireEvent.click(selection);
  const retry = screen.getByRole("button", { name: "Repetir 1 item selecionado" });
  fireEvent.click(retry);

  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Revise a seleção e tente novamente",
  );
  expect(selection).toBeChecked();
  expect(retry).toHaveFocus();
  expect(screen.queryByText(/internal command|path details/i)).not.toBeInTheDocument();
});

test("restores selection and retry focus when a spawned retry emits a terminal error", async () => {
  let onRetryEvent: JobEventHandler | undefined;
  startSelectedRetryMock.mockImplementation(async (_request, onEvent) => {
    onRetryEvent = onEvent;
    return "job-retry-1";
  });
  renderReview();
  await screen.findByRole("table", { name: "Itens para revisão" });

  const selection = screen.getByRole("checkbox", { name: "Selecionar item R-10" });
  fireEvent.click(selection);
  const retry = screen.getByRole("button", { name: "Repetir 1 item selecionado" });
  fireEvent.click(retry);
  await waitFor(() => expect(onRetryEvent).toBeDefined());

  await act(async () => onRetryEvent?.({
    event: "error",
    jobId: "job-retry-1",
    message: "C:/private/worker command failed",
    exitCode: 1,
  }));

  expect(await screen.findByRole("alert")).toHaveTextContent("Revise a seleção e tente novamente");
  expect(selection).toBeChecked();
  expect(retry).toHaveFocus();
  expect(screen.queryByText(/private|worker command/i)).not.toBeInTheDocument();
});

test("restores selection and retry focus when a spawned retry finishes as cancelled", async () => {
  let onRetryEvent: JobEventHandler | undefined;
  startSelectedRetryMock.mockImplementation(async (_request, onEvent) => {
    onRetryEvent = onEvent;
    return "job-retry-1";
  });
  renderReview();
  await screen.findByRole("table", { name: "Itens para revisão" });

  const selection = screen.getByRole("checkbox", { name: "Selecionar item R-10" });
  fireEvent.click(selection);
  expect(selection).toBeChecked();
  const retry = screen.getByRole("button", { name: "Repetir 1 item selecionado" });
  fireEvent.click(retry);
  await waitFor(() => expect(onRetryEvent).toBeDefined());

  await act(async () => onRetryEvent?.({
    event: "finished",
    jobId: "job-retry-1",
    outcome: "cancelled",
    exitCode: 130,
  }));

  expect(await screen.findByRole("alert")).toHaveTextContent(
    "A repetição foi cancelada. Revise a seleção e tente novamente.",
  );
  expect(selection).toBeChecked();
  expect(retry).toHaveFocus();
});

test("refreshes the remote page and reconciles selection after spawned retry succeeds", async () => {
  let onRetryEvent: JobEventHandler | undefined;
  const refreshedPage: ReviewPage = {
    ...firstPage,
    rows: [{ ...firstPage.rows[0]!, status: "llm" }],
    counts: { ...firstPage.counts, llm: 9, failed: 1 },
    total: 1,
    totalPages: 1,
    reportArtifactId: "artifact-report-8",
  };
  loadReviewMock.mockResolvedValueOnce(firstPage).mockResolvedValueOnce(refreshedPage);
  startSelectedRetryMock.mockImplementation(async (_request, onEvent) => {
    onRetryEvent = onEvent;
    return "job-retry-1";
  });
  renderReview();
  await screen.findByRole("table", { name: "Itens para revisão" });

  const selection = screen.getByRole("checkbox", { name: "Selecionar item R-10" });
  fireEvent.click(selection);
  fireEvent.click(screen.getByRole("button", { name: "Repetir 1 item selecionado" }));
  await waitFor(() => expect(onRetryEvent).toBeDefined());

  await act(async () => onRetryEvent?.({
    event: "finished",
    jobId: "job-retry-1",
    outcome: "succeeded",
    exitCode: 0,
  }));

  await waitFor(() => expect(loadReviewMock).toHaveBeenCalledTimes(2));
  expect(within(screen.getByRole("table", { name: "Itens para revisão" })).getByText("Motor local")).toBeInTheDocument();
  expect(screen.getByRole("checkbox", { name: "Selecionar item R-10" })).not.toBeChecked();
  expect(screen.getByRole("checkbox", { name: "Selecionar item R-10" })).toBeDisabled();
  expect(screen.getByRole("list", { name: "Contadores da revisão" })).toHaveTextContent(/Motor local9.*Falhas1/);
  expect(screen.getByRole("status", { name: "Relatório registrado atual" })).toHaveTextContent("artifact-report-8");
});

test("leaves preview keyboard activation to native buttons without duplicate handlers", async () => {
  renderReview();
  await screen.findByRole("table", { name: "Itens para revisão" });

  const previewTrigger = screen.getByRole("button", { name: "Pré-visualizar relatório" });
  expect(previewTrigger.tagName).toBe("BUTTON");
  previewTrigger.focus();
  expect(previewTrigger).toHaveFocus();

  const openKey = new KeyboardEvent("keydown", {
    key: " ",
    code: "Space",
    bubbles: true,
    cancelable: true,
  });
  let openKeyNotCancelled = false;
  await act(async () => {
    openKeyNotCancelled = previewTrigger.dispatchEvent(openKey);
  });
  expect(openKeyNotCancelled).toBe(true);
  expect(openKey.defaultPrevented).toBe(false);
  expect(previewArtifactMock).not.toHaveBeenCalled();

  await act(async () => previewTrigger.click());
  expect(await screen.findByRole("heading", { name: "Prévia do relatório" })).toHaveFocus();

  const closePreview = screen.getByRole("button", { name: "Fechar prévia" });
  expect(closePreview.tagName).toBe("BUTTON");
  closePreview.focus();
  const closeKey = new KeyboardEvent("keydown", {
    key: "Enter",
    code: "Enter",
    bubbles: true,
    cancelable: true,
  });
  let closeKeyNotCancelled = false;
  await act(async () => {
    closeKeyNotCancelled = closePreview.dispatchEvent(closeKey);
  });
  expect(closeKeyNotCancelled).toBe(true);
  expect(closeKey.defaultPrevented).toBe(false);
  expect(screen.getByRole("heading", { name: "Prévia do relatório" })).toBeInTheDocument();

  act(() => closePreview.click());
  await waitFor(() => expect(previewTrigger).toHaveFocus());
});

test("previews only the registered artifact id and renders its content as text", async () => {
  previewArtifactMock.mockResolvedValue({
    artifactId: "artifact-report-7",
    content: '<img src="x" onerror="alert(1)">',
    truncated: true,
  });
  renderReview();
  await screen.findByRole("table", { name: "Itens para revisão" });

  fireEvent.click(screen.getByRole("button", { name: "Pré-visualizar relatório" }));

  expect(await screen.findByRole("heading", { name: "Prévia do relatório" })).toHaveFocus();
  expect(previewArtifactMock).toHaveBeenCalledWith("artifact-report-7");
  expect(previewArtifactMock).toHaveBeenCalledOnce();
  expect(screen.getByText('<img src="x" onerror="alert(1)">')).toBeInTheDocument();
  expect(document.querySelector("img")).toBeNull();
  expect(screen.getByRole("status", { name: "Limite da prévia" })).toHaveTextContent("limitada");
});
