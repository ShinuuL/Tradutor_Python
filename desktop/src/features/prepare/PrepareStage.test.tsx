import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import { WorkflowProvider, useWorkflow } from "../../state/workflow";
import { PrepareStage } from "./PrepareStage";

const { openMock, detectAdapterMock, startScanMock, linkExistingTranslationMock } = vi.hoisted(() => ({ openMock: vi.fn(), detectAdapterMock: vi.fn(), startScanMock: vi.fn(), linkExistingTranslationMock: vi.fn() }));

vi.mock("@tauri-apps/plugin-dialog", () => ({ open: openMock }));
vi.mock("../../ipc/client", () => ({ detectAdapter: detectAdapterMock, startScan: startScanMock, linkExistingTranslation: linkExistingTranslationMock }));

beforeEach(() => {
  openMock.mockReset();
  detectAdapterMock.mockReset();
  startScanMock.mockReset();
  linkExistingTranslationMock.mockReset();
});

function ExistingScanFixture() {
  const { state, dispatch } = useWorkflow();
  return <>
    <button onClick={() => dispatch({ type: "scanCompleted", scanJsonl: "C:/Reports/old/scan.jsonl" })}>Seed old project</button>
    <output aria-label="Translation destination">{state.translate.outputDir}</output>
    <output aria-label="Translation scan">{state.translate.scanJsonl}</output>
    <output aria-label="Active stage">{state.activeStage}</output>
    <output aria-label="Review project">{state.review?.projectId ?? ""}</output>
    <output aria-label="Review artifact">{state.review?.reportArtifactId ?? ""}</output>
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

// A tela de vincular da etapa Revisar diz "sem refazer Preparar ou Traduzir",
// mas so renderiza sem projeto gerenciado — e Revisar so abria com um job
// concluido, que exige justamente Preparar e Traduzir. Sem uma porta em
// Preparar, retomar um resultado antigo era impossivel num inicio frio.
test("resumes an already translated folder from Prepare and opens Review", async () => {
  openMock.mockResolvedValue("C:/Reports/Lulumachi/traduzido");
  linkExistingTranslationMock.mockResolvedValue({ projectId: "Lulumachi", reportArtifactId: "artifact-report-7" });
  render(<WorkflowProvider hydrateOnMount={false}><ExistingScanFixture /></WorkflowProvider>);

  fireEvent.click(screen.getByRole("button", { name: "Retomar resultado já traduzido" }));

  await waitFor(() => expect(screen.getByLabelText("Active stage")).toHaveTextContent("review"));
  expect(linkExistingTranslationMock).toHaveBeenCalledWith({ translatedDir: "C:/Reports/Lulumachi/traduzido" });
  expect(screen.getByLabelText("Review project")).toHaveTextContent("Lulumachi");
  expect(screen.getByLabelText("Review artifact")).toHaveTextContent("artifact-report-7");
  expect(startScanMock).not.toHaveBeenCalled();
});

test("keeps the user in Prepare and explains when the translated folder cannot be linked", async () => {
  openMock.mockResolvedValue("C:/Reports/Lulumachi/traduzido");
  linkExistingTranslationMock.mockRejectedValue(new Error("MissingProjectScan"));
  render(<WorkflowProvider hydrateOnMount={false}><ExistingScanFixture /></WorkflowProvider>);

  fireEvent.click(screen.getByRole("button", { name: "Retomar resultado já traduzido" }));

  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("MissingProjectScan"));
  expect(screen.getByLabelText("Active stage")).toHaveTextContent("prepare");
  expect(screen.getByLabelText("Review project")).toHaveTextContent("");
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
