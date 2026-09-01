import { ActivityBar } from "./components/ActivityBar";
import { LogPanel } from "./components/LogPanel";
import { StageNavigation } from "./components/StageNavigation";
import { StatusBanner } from "./components/StatusBanner";
import { PrepareStage } from "./features/prepare/PrepareStage";
import { ReviewStage } from "./features/review/ReviewStage";
import { TranslateStage } from "./features/translate/TranslateStage";
import { cancelJob } from "./ipc/client";
import { canSelectStage, useWorkflow, WorkflowProvider, type WorkflowStage, type WorkflowStatus } from "./state/workflow";

const stageLabels: Record<WorkflowStage, string> = { prepare: "Preparar", translate: "Traduzir", review: "Revisar", apply: "Aplicar" };
const stageDescriptions: Record<WorkflowStage, string> = {
  prepare: "Defina um projeto para iniciar uma varredura somente leitura.",
  translate: "A tradução será configurada depois que houver um relatório de varredura.",
  review: "A revisão ficará disponível quando uma tradução produzir itens para análise.",
  apply: "A aplicação continuará bloqueada até haver uma tradução válida e confirmada.",
};

function statusForStage(stage: WorkflowStage, activeStage: WorkflowStage, status: WorkflowStatus, selectable: boolean): WorkflowStatus {
  return stage === activeStage ? status : selectable ? "completed" : "blocked";
}

function AppShell() {
  const { state, dispatch } = useWorkflow();
  const stages = (Object.keys(stageLabels) as WorkflowStage[]).map((stage) => {
    const selectable = canSelectStage(state, stage);
    return { id: stage, label: stageLabels[stage], selectable, status: statusForStage(stage, state.activeStage, state.status, selectable) };
  });
  const logs = state.error ? [...state.logs, { level: "error" as const, message: state.error.message }] : state.logs;
  const stageContent = state.activeStage === "prepare"
    ? <PrepareStage />
    : state.activeStage === "translate"
      ? <TranslateStage />
      : state.activeStage === "review"
        ? <ReviewStage />
        : <section aria-labelledby="active-stage-title"><h2 id="active-stage-title">{stageLabels[state.activeStage]}</h2><StatusBanner variant="attention" message={stageDescriptions[state.activeStage]} /><p>{stageDescriptions[state.activeStage]}</p></section>;
  const cancelActiveJob = () => {
    if (!state.job || state.status !== "running") return;
    void cancelJob(state.job.id)
      .then(() => dispatch({ type: "jobCancelled", jobId: state.job!.id }))
      .catch(() => dispatch({ type: "jobFailed", jobId: state.job!.id, message: "Não foi possível cancelar a operação.", recoverable: true }));
  };

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">Pular para o conteúdo principal</a>
      <header className="app-header"><div><p className="eyebrow">TradutorDGames</p><h1>Tradução segura de jogos</h1></div><p>Estado global: {state.status}</p></header>
      <div className="app-layout">
        <aside className="stage-sidebar"><StageNavigation activeStage={state.activeStage} stages={stages} onStageSelect={(stage) => dispatch({ type: "stageSelected", stage })} /></aside>
        <main id="main-content" className="stage-content" tabIndex={-1}>{stageContent}</main>
      </div>
      <ActivityBar operation={state.job ? `Operação: ${state.job.operation}` : "Nenhuma operação em andamento"} status={state.status} completed={state.progress?.completed ?? 0} total={state.progress?.total} onCancel={cancelActiveJob} />
      <details className="log-details"><summary>Ver atividade técnica</summary><LogPanel entries={logs} terminalError={state.error?.message} /></details>
    </div>
  );
}

export default function App() { return <WorkflowProvider><AppShell /></WorkflowProvider>; }
