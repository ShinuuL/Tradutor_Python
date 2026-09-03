import type { JobEvent } from "../../domain/contracts";
import { open } from "@tauri-apps/plugin-dialog";
import { startLowCost, startNoTokens, startTranslation } from "../../ipc/client";
import { InfoTooltip } from "../../components/InfoTooltip";
import { type TranslationMode, useWorkflow } from "../../state/workflow";

const modeDescriptions: Record<TranslationMode, string> = {
  translate: "Usa memória e o motor local para os itens ainda pendentes.",
  noTokens: "Usa somente memória/glossário e lista as pendências sem chamar um motor.",
  lowCost: "Reutiliza memória e envia somente itens dentro do limite de similaridade escolhido.",
};

export function TranslateStage() {
  const { state, dispatch } = useWorkflow();
  const { translate } = state;
  const configure = (changes: Partial<typeof translate>) => dispatch({ type: "translationConfigured", payload: { ...translate, ...changes } });
  const selectPath = async (field: "outputDir" | "gameTm" | "globalTm", title: string, directory: boolean) => {
    const selection = await open({ directory, multiple: false, title });
    if (typeof selection === "string") configure({ [field]: selection });
  };
  const onEvent = (event: JobEvent) => {
    if (event.event === "progress") dispatch({ type: "jobProgressed", jobId: event.jobId, completed: event.completed, total: event.total });
    if (event.event === "artifact") dispatch({ type: "jobArtifacted", jobId: event.jobId, kind: event.kind, path: event.path });
    if (event.event === "log") dispatch({ type: "jobEventLogged", jobId: event.jobId, level: event.level, message: event.message });
    if (event.event === "error") dispatch({ type: "jobFailed", jobId: event.jobId, message: event.message, recoverable: true });
    if (event.event === "finished") dispatch({ type: "jobFinished", jobId: event.jobId, outcome: event.outcome });
  };
  const start = async () => {
    if (!translate.scanJsonl || !translate.outputDir.trim()) return;
    try {
      const start = translate.mode === "noTokens"
        ? await startNoTokens({ scanJsonl: translate.scanJsonl, outputDir: translate.outputDir, engineName: "auto", ...(translate.gameTm ? { gameTm: translate.gameTm } : {}), ...(translate.globalTm ? { globalTm: translate.globalTm } : {}) }, onEvent)
        : translate.mode === "lowCost"
          ? await startLowCost({ scanJsonl: translate.scanJsonl, outputDir: translate.outputDir, chunkSize: translate.chunkSize, threshold: translate.threshold, ...(translate.gameTm ? { gameTm: translate.gameTm } : {}), ...(translate.globalTm ? { globalTm: translate.globalTm } : {}), ...(translate.engineUrl ? { engineUrl: translate.engineUrl } : {}), ...(translate.engineModel ? { engineModel: translate.engineModel } : {}) }, onEvent)
          : await startTranslation({ scanJsonl: translate.scanJsonl, outputDir: translate.outputDir, mode: "translate", chunkSize: translate.chunkSize }, onEvent);
      dispatch({
        type: "jobStarted",
        jobId: typeof start === "string" ? start : start.jobId,
        operation: translate.mode,
        ...(typeof start === "string" ? {} : { projectId: start.projectId }),
      });
    } catch {
      dispatch({ type: "jobFailed", jobId: state.job?.id ?? "translation", message: "Não foi possível iniciar a tradução.", recoverable: true });
    }
  };

  if (!translate.scanJsonl) return <p role="status">Conclua uma varredura para configurar a tradução.</p>;
  return <section className="stage-form" aria-labelledby="translate-stage-title">
    <h2 id="translate-stage-title">Traduzir</h2>
    <p>Relatório: <code>{translate.scanJsonl}</code></p>
    <fieldset>
      <legend>Modo de tradução</legend>
      <div role="radiogroup" aria-label="Modo de tradução">
        {(Object.keys(modeDescriptions) as TranslationMode[]).map((mode) => <label className="mode-option" key={mode}><input type="radio" name="translation-mode" checked={translate.mode === mode} onChange={() => configure({ mode })} /> {mode === "translate" ? "Completa" : mode === "noTokens" ? "Sem tokens" : "Baixo custo"}<span>{modeDescriptions[mode]}</span><InfoTooltip content={modeDescriptions[mode]}><button type="button" aria-label={`Ajuda sobre ${mode}`}>i</button></InfoTooltip></label>)}
      </div>
    </fieldset>
    <div className="form-grid">
      <label>Pasta de saída<input value={translate.outputDir} readOnly /></label><button type="button" onClick={() => selectPath("outputDir", "Selecione a pasta de saída", true)}>Selecionar pasta de saída</button>
      <label>Memória do jogo<input value={translate.gameTm} readOnly /></label><button type="button" onClick={() => selectPath("gameTm", "Selecione a memória do jogo", false)}>Selecionar memória do jogo</button>
      <label>Memória global<input value={translate.globalTm} readOnly /></label><button type="button" onClick={() => selectPath("globalTm", "Selecione a memória global", false)}>Selecionar memória global</button>
      {translate.mode !== "noTokens" && <><label>Tamanho do lote<input type="number" min="1" value={translate.chunkSize} onChange={(event) => configure({ chunkSize: Number(event.target.value) })} /></label><label>URL do Ollama<input value={translate.engineUrl} onChange={(event) => configure({ engineUrl: event.target.value })} /></label><label>Modelo Ollama<input value={translate.engineModel} onChange={(event) => configure({ engineModel: event.target.value })} /></label></>}
      {translate.mode === "lowCost" && <label>Limite de similaridade<input type="number" min="0" max="1" step="0.01" value={translate.threshold} onChange={(event) => configure({ threshold: Number(event.target.value) })} /></label>}
    </div>
    <button type="button" onClick={start} disabled={state.status === "running" || !translate.outputDir.trim()}>Iniciar tradução</button>
  </section>;
}
