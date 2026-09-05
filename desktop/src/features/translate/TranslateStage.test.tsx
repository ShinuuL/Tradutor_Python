import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import { useEffect } from "react";
import { WorkflowProvider, useWorkflow } from "../../state/workflow";
import { TranslateStage } from "./TranslateStage";

const { startNoTokensMock, startLowCostMock, startTranslationMock, discoverModelsMock } = vi.hoisted(() => ({ startNoTokensMock: vi.fn(), startLowCostMock: vi.fn(), startTranslationMock: vi.fn(), discoverModelsMock: vi.fn() }));
const { openMock } = vi.hoisted(() => ({ openMock: vi.fn() }));

vi.mock("../../ipc/client", () => ({ startNoTokens: startNoTokensMock, startLowCost: startLowCostMock, startTranslation: startTranslationMock, discoverModels: discoverModelsMock }));
vi.mock("@tauri-apps/plugin-dialog", () => ({ open: openMock }));

function SeededStage() {
  const { dispatch } = useWorkflow();
  useEffect(() => { dispatch({ type: "scanCompleted", scanJsonl: "C:/Reports/example/scan.jsonl" }); }, [dispatch]);
  return <TranslateStage />;
}

beforeEach(() => {
  startNoTokensMock.mockReset();
  startLowCostMock.mockReset();
  startTranslationMock.mockReset();
  openMock.mockReset();
  discoverModelsMock.mockReset();
  discoverModelsMock.mockResolvedValue(discoveryWith(["qwen2.5:7b-instruct", "llama3.1:8b"]));
});

function discoveryWith(models: string[], error: string | null = null) {
  return {
    servers: [{ baseUrl: "http://localhost:11434/v1", label: "Ollama", models, reachable: error === null, error }],
    defaultBaseUrl: "http://localhost:11434/v1",
    defaultModel: models[0] ?? null,
  };
}

test("offers all translation modes and hides Ollama controls in no-token mode", async () => {
  render(<WorkflowProvider><SeededStage /></WorkflowProvider>);

  expect(await screen.findByRole("radiogroup", { name: "Modo de tradução" })).toBeInTheDocument();
  expect(screen.getByRole("radio", { name: /Completa/i })).toBeChecked();
  fireEvent.click(screen.getByRole("radio", { name: /Sem tokens/i }));

  expect(screen.queryByLabelText("URL do Ollama")).not.toBeInTheDocument();
  expect(screen.queryByLabelText("Memória do jogo")).not.toBeInTheDocument();
  expect(screen.queryByLabelText("Memória global")).not.toBeInTheDocument();
  expect(screen.getByText(/somente memória\/glossário/i)).toBeInTheDocument();
});

test("sends no Ollama configuration in no-token mode", async () => {
  startNoTokensMock.mockResolvedValue({ jobId: "job-no-tokens", projectId: "game-1" });
  render(<WorkflowProvider><SeededStage /></WorkflowProvider>);
  await screen.findByRole("radiogroup", { name: "Modo de tradução" });

  fireEvent.click(screen.getByRole("radio", { name: /Sem tokens/i }));
  openMock.mockResolvedValue("C:/Reports/example/translated");
  fireEvent.click(screen.getByRole("button", { name: "Selecionar pasta de saída" }));
  await waitFor(() => expect(screen.getByLabelText("Pasta de saída")).toHaveValue("C:/Reports/example/translated"));
  fireEvent.click(screen.getByRole("button", { name: "Iniciar tradução" }));

  await waitFor(() => expect(startNoTokensMock).toHaveBeenCalledOnce());
  expect(startNoTokensMock.mock.calls[0]?.[0]).toEqual({
    scanJsonl: "C:/Reports/example/scan.jsonl",
    outputDir: "C:/Reports/example/translated",
    engineName: "auto",
  });
});

test("sends a valid threshold for low-cost translation", async () => {
  startLowCostMock.mockResolvedValue("job-low-cost");
  render(<WorkflowProvider><SeededStage /></WorkflowProvider>);
  await screen.findByRole("radiogroup", { name: "Modo de tradução" });

  fireEvent.click(screen.getByRole("radio", { name: /Baixo custo/i }));
  openMock.mockResolvedValue("C:/Reports/example/translated");
  fireEvent.click(screen.getByRole("button", { name: "Selecionar pasta de saída" }));
  await waitFor(() => expect(screen.getByLabelText("Pasta de saída")).toHaveValue("C:/Reports/example/translated"));
  fireEvent.change(screen.getByLabelText("Limite de similaridade"), { target: { value: "0.9" } });
  fireEvent.click(screen.getByRole("button", { name: "Iniciar tradução" }));

  await waitFor(() => expect(startLowCostMock).toHaveBeenCalledOnce());
  expect(startLowCostMock.mock.calls[0]?.[0]).toMatchObject({ threshold: 0.9, scanJsonl: "C:/Reports/example/scan.jsonl" });
});

test("lists the models found on the machine as a picker instead of free text", async () => {
  render(<WorkflowProvider><SeededStage /></WorkflowProvider>);
  await screen.findByRole("radiogroup", { name: "Modo de tradução" });

  await waitFor(() => expect(discoverModelsMock).toHaveBeenCalled());
  const picker = await screen.findByLabelText("Modelo Ollama");
  expect(picker.tagName).toBe("SELECT");
  expect(screen.getByRole("option", { name: "llama3.1:8b" })).toBeInTheDocument();
  expect(await screen.findByText(/2 modelo\(s\) encontrado\(s\)/)).toBeInTheDocument();
});

test("explains how to fix an unreachable engine instead of failing silently", async () => {
  discoverModelsMock.mockResolvedValue(discoveryWith([], "sem resposta em http://localhost:11434/v1/models"));
  render(<WorkflowProvider><SeededStage /></WorkflowProvider>);
  await screen.findByRole("radiogroup", { name: "Modo de tradução" });

  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent(/Nenhum modelo encontrado/);
  expect(alert).toHaveTextContent(/ollama serve/);
  expect(screen.getByLabelText("Modelo Ollama").tagName).toBe("INPUT");
});

test("replaces a saved model that is no longer installed on the server", async () => {
  discoverModelsMock.mockResolvedValue(discoveryWith(["llama3.1:8b"]));
  render(<WorkflowProvider><SeededStage /></WorkflowProvider>);
  await screen.findByRole("radiogroup", { name: "Modo de tradução" });

  await waitFor(() => expect(screen.getByLabelText("Modelo Ollama")).toHaveValue("llama3.1:8b"));
});

test("passes the chosen model to the full translation run", async () => {
  startTranslationMock.mockResolvedValue("job-translate");
  render(<WorkflowProvider><SeededStage /></WorkflowProvider>);
  await screen.findByRole("radiogroup", { name: "Modo de tradução" });
  await waitFor(() => expect(screen.getByLabelText("Modelo Ollama").tagName).toBe("SELECT"));

  fireEvent.change(screen.getByLabelText("Modelo Ollama"), { target: { value: "llama3.1:8b" } });
  openMock.mockResolvedValue("C:/Reports/example/translated");
  fireEvent.click(screen.getByRole("button", { name: "Selecionar pasta de saída" }));
  await waitFor(() => expect(screen.getByLabelText("Pasta de saída")).toHaveValue("C:/Reports/example/translated"));
  fireEvent.click(screen.getByRole("button", { name: "Iniciar tradução" }));

  await waitFor(() => expect(startTranslationMock).toHaveBeenCalledOnce());
  expect(startTranslationMock.mock.calls[0]?.[0]).toMatchObject({ engineModel: "llama3.1:8b", mode: "translate" });
});

test("repairs a saved engine URL that is missing the OpenAI-compatible prefix", async () => {
  // A raiz nua responde 404 em toda requisicao de traducao, com a mesma
  // aparencia de "modelo errado": a URL normalizada precisa voltar ao campo.
  discoverModelsMock.mockResolvedValue(discoveryWith(["qwen2.5:7b-instruct"]));
  render(<WorkflowProvider><SeededStage /></WorkflowProvider>);
  await screen.findByRole("radiogroup", { name: "Modo de tradução" });
  fireEvent.change(screen.getByLabelText("URL do Ollama"), { target: { value: "http://localhost:11434" } });

  await waitFor(() => expect(screen.getByLabelText("URL do Ollama")).toHaveValue("http://localhost:11434/v1"));
});

test("keeps an engine URL that already carries the prefix untouched", async () => {
  render(<WorkflowProvider><SeededStage /></WorkflowProvider>);
  await screen.findByRole("radiogroup", { name: "Modo de tradução" });

  await waitFor(() => expect(discoverModelsMock).toHaveBeenCalled());
  expect(screen.getByLabelText("URL do Ollama")).toHaveValue("http://localhost:11434/v1");
});

test("explains an out-of-project output folder instead of a generic failure", async () => {
  // Causa real do erro que a tela mostrava como "Não foi possível iniciar a
  // tradução": a pasta do jogo, que o host recusa com OutsideProject.
  startTranslationMock.mockRejectedValue(new Error("invalid request: path is outside the managed project directory"));
  render(<WorkflowProvider><SeededStage /></WorkflowProvider>);
  await screen.findByRole("radiogroup", { name: "Modo de tradução" });
  openMock.mockResolvedValue("D:/Segredo/Lulumachi");
  fireEvent.click(screen.getByRole("button", { name: "Selecionar pasta de saída" }));
  await waitFor(() => expect(screen.getByLabelText("Pasta de saída")).toHaveValue("D:/Segredo/Lulumachi"));

  fireEvent.click(screen.getByRole("button", { name: "Iniciar tradução" }));

  const message = await screen.findByText(/pasta de saída precisa ficar dentro da pasta do projeto/i);
  expect(message).toBeInTheDocument();
  expect(screen.getByText(/só são alterados na etapa Aplicar/i)).toBeInTheDocument();
});

test("suggests an output folder inside the project as soon as the scan lands", async () => {
  render(<WorkflowProvider><SeededStage /></WorkflowProvider>);
  await screen.findByRole("radiogroup", { name: "Modo de tradução" });

  expect(screen.getByLabelText("Pasta de saída")).toHaveValue("C:/Reports/example/traduzido");
});

test("opens the folder picker inside the project, not the last visited folder", async () => {
  render(<WorkflowProvider><SeededStage /></WorkflowProvider>);
  await screen.findByRole("radiogroup", { name: "Modo de tradução" });
  openMock.mockResolvedValue("C:/Reports/example/traduzido");

  fireEvent.click(screen.getByRole("button", { name: "Selecionar pasta de saída" }));

  await waitFor(() => expect(openMock).toHaveBeenCalled());
  expect(openMock.mock.calls[0]?.[0]).toMatchObject({ defaultPath: "C:/Reports/example" });
});

test("a failed start does not mark the previous scan job as failed", async () => {
  // O rodape mostrava "Operacao: scan error" com texto de traducao porque a
  // falha era despachada com o jobId do job anterior.
  function ScanThenTranslate() {
    const { state, dispatch } = useWorkflow();
    useEffect(() => {
      dispatch({ type: "jobStarted", jobId: "scan-1", operation: "scan" });
      dispatch({ type: "jobFinished", jobId: "scan-1", outcome: "succeeded" });
      dispatch({ type: "scanCompleted", scanJsonl: "C:/Reports/example/scan.jsonl" });
    }, [dispatch]);
    return <><TranslateStage /><span data-testid="job">{`${state.job?.operation ?? "none"}:${state.job?.outcome ?? "none"}`}</span></>;
  }
  startTranslationMock.mockRejectedValue(new Error("invalid request: path is outside the managed project directory"));
  render(<WorkflowProvider><ScanThenTranslate /></WorkflowProvider>);
  await screen.findByRole("radiogroup", { name: "Modo de tradução" });

  fireEvent.click(screen.getByRole("button", { name: "Iniciar tradução" }));

  await screen.findByRole("alert");
  expect(screen.getByTestId("job")).toHaveTextContent("scan:succeeded");
});
