import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import { WorkflowProvider, useWorkflow } from "../../state/workflow";
import { PrepareStage } from "./PrepareStage";

const { openMock, detectAdapterMock, startScanMock } = vi.hoisted(() => ({ openMock: vi.fn(), detectAdapterMock: vi.fn(), startScanMock: vi.fn() }));

vi.mock("@tauri-apps/plugin-dialog", () => ({ open: openMock }));
vi.mock("../../ipc/client", () => ({ detectAdapter: detectAdapterMock, startScan: startScanMock }));

beforeEach(() => {
  openMock.mockReset();
  detectAdapterMock.mockReset();
  startScanMock.mockReset();
});

function ExistingScanFixture() {
  const { state, dispatch } = useWorkflow();
  return <>
    <button onClick={() => dispatch({ type: "scanCompleted", scanJsonl: "C:/Reports/old/scan.jsonl" })}>Seed old project</button>
    <output aria-label="Translation destination">{state.translate.outputDir}</output>
    <output aria-label="Translation scan">{state.translate.scanJsonl}</output>
    <output aria-label="Active stage">{state.activeStage}</output>
    <PrepareStage />
  </>;
}

test("opens an existing scan and replaces the old project's translation destination", async () => {
  openMock.mockResolvedValue("C:/Reports/Lulumachi_reinicio/scan.jsonl");
  render(<WorkflowProvider hydrateOnMount={false}><ExistingScanFixture /></WorkflowProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Seed old project" }));
  expect(screen.getByLabelText("Translation destination")).toHaveTextContent("C:/Reports/old/traduzido");
  fireEvent.click(screen.getByRole("button", { name: "Usar varredura existente" }));
  await waitFor(() => expect(screen.getByLabelText("Translation scan")).toHaveTextContent("C:/Reports/Lulumachi_reinicio/scan.jsonl"));
  expect(screen.getByLabelText("Translation destination")).toHaveTextContent("C:/Reports/Lulumachi_reinicio/traduzido");
  expect(screen.getByLabelText("Active stage")).toHaveTextContent("translate");
  expect(startScanMock).not.toHaveBeenCalled();
});

test("keeps the read-only scan warning and starts a configured scan", async () => {
  openMock.mockResolvedValueOnce("C:/Games/example").mockResolvedValueOnce("C:/Reports/example");
  detectAdapterMock.mockResolvedValue({ engine: "renpy", adapter: "RenPyAdapter", metadata: { scripts: 2 } });
  startScanMock.mockResolvedValue("job-scan");

  render(<WorkflowProvider><PrepareStage /></WorkflowProvider>);

  expect(screen.getByRole("status")).toHaveTextContent("não modifica arquivos do jogo");
  fireEvent.click(screen.getByRole("button", { name: "Adicionar pasta de jogo" }));
  await waitFor(() => expect(screen.getByLabelText("Pastas de jogo")).toHaveValue("C:/Games/example"));
  expect(await screen.findByText(/Adapter: RenPyAdapter/)).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Selecionar destino do relatório" }));
  await waitFor(() => expect(screen.getByLabelText("Destino do relatório")).toHaveValue("C:/Reports/example"));
  fireEvent.click(screen.getByRole("button", { name: "Iniciar varredura" }));

  await waitFor(() => expect(startScanMock).toHaveBeenCalledOnce());
  expect(startScanMock.mock.calls[0]?.[0]).toMatchObject({ roots: ["C:/Games/example"], outputBase: "C:/Reports/example", maxFileMb: 64 });
  expect(startScanMock.mock.calls[0]?.[0]).not.toHaveProperty("scanPreset");
});

test("shows an explicit fallback when the adapter detector cannot identify an engine", async () => {
  openMock.mockResolvedValue("C:/Games/unknown");
  detectAdapterMock.mockResolvedValue({ engine: "unknown", adapter: "FallbackAdapter", metadata: {} });

  render(<WorkflowProvider><PrepareStage /></WorkflowProvider>);

  fireEvent.click(screen.getByRole("button", { name: "Adicionar pasta de jogo" }));

  expect(await screen.findByText(/Engine não reconhecida/i)).toBeInTheDocument();
  expect(screen.getByText(/Adapter: FallbackAdapter/)).toBeInTheDocument();
});
