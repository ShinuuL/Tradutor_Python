import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import { useEffect } from "react";
import { WorkflowProvider, useWorkflow } from "../../state/workflow";
import { TranslateStage } from "./TranslateStage";

const { startNoTokensMock, startLowCostMock, startTranslationMock } = vi.hoisted(() => ({ startNoTokensMock: vi.fn(), startLowCostMock: vi.fn(), startTranslationMock: vi.fn() }));
const { openMock } = vi.hoisted(() => ({ openMock: vi.fn() }));

vi.mock("../../ipc/client", () => ({ startNoTokens: startNoTokensMock, startLowCost: startLowCostMock, startTranslation: startTranslationMock }));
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
});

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
