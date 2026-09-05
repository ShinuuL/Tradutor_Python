import { useCallback, useEffect, useRef, useState } from "react";
import type { EngineDiscovery, JobEvent } from "../../domain/contracts";
import { open } from "@tauri-apps/plugin-dialog";
import { discoverModels, startLowCost, startNoTokens, startTranslation } from "../../ipc/client";
import { InfoTooltip } from "../../components/InfoTooltip";
import { parentDirectoryOf, type TranslationMode, useWorkflow } from "../../state/workflow";

// O host responde em ingles tecnico ("path is outside the managed project
// directory"). O unico caso que o usuario realmente encontra e a pasta de
// saida apontada para fora do projeto (a pasta do jogo, quase sempre), e
// para esse vale explicar o que fazer em vez de repassar o texto cru.
function describeStartFailure(error: unknown): string {
  const detail = error instanceof Error ? error.message : String(error ?? "");
  if (detail.includes("outside the managed project")) {
    return "A pasta de saída precisa ficar dentro da pasta do projeto, ao lado do relatório da varredura. Não aponte para a pasta do jogo: os arquivos do jogo só são alterados na etapa Aplicar, com backup.";
  }
  return detail.trim() === ""
    ? "Não foi possível iniciar a tradução."
    : `Não foi possível iniciar a tradução: ${detail}`;
}

const modeDescriptions: Record<TranslationMode, string> = {
  translate: "Usa memória e o motor local para os itens ainda pendentes.",
  noTokens: "Usa somente memória/glossário e lista as pendências sem chamar um motor.",
  lowCost: "Reutiliza memória e envia somente itens dentro do limite de similaridade escolhido.",
};

export function TranslateStage() {
  const { state, dispatch } = useWorkflow();
  const { translate } = state;
  const configure = (changes: Partial<typeof translate>) => dispatch({ type: "translationConfigured", payload: { ...translate, ...changes } });
  // A descoberta é local à etapa: é um retrato do que está no ar agora, não
  // preferência a persistir. Só o modelo escolhido entra no estado do fluxo.
  const [discovery, setDiscovery] = useState<EngineDiscovery | null>(null);
  const [discovering, setDiscovering] = useState(false);
  const [discoveryError, setDiscoveryError] = useState<string | null>(null);
  const [manualModel, setManualModel] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);
  const engineUrl = translate.engineUrl;
  // A sondagem e assincrona e nao pode ser refeita a cada tecla, entao o
  // callback e memoizado; sem esta ref ele despacharia a fatia `translate`
  // congelada na primeira renderizacao e apagaria o scan ja concluido.
  const translateRef = useRef(translate);
  translateRef.current = translate;

  const refreshModels = useCallback(async (url: string, currentModel: string) => {
    setDiscovering(true);
    setDiscoveryError(null);
    try {
      const found = await discoverModels(url || undefined);
      setDiscovery(found);
      const server = found.servers[0];
      const models = server?.models ?? [];
      if (!server?.reachable) {
        setDiscoveryError(server?.error ?? "Nenhum servidor de tradução respondeu.");
        return;
      }
      // Duas correções que evitam um 404 no meio do lote, aplicadas antes de
      // o usuário conseguir iniciar: a URL sem o prefixo `/v1` (o motor monta
      // `{base}/chat/completions`) e um modelo salvo que não está mais
      // instalado. A URL normalizada volta do sidecar, então grava-se aqui o
      // valor que a tradução vai de fato usar.
      const repaired: Partial<typeof translateRef.current> = {};
      if (found.defaultBaseUrl !== url) repaired.engineUrl = found.defaultBaseUrl;
      if (models.length > 0 && !models.includes(currentModel)) {
        repaired.engineModel = found.defaultModel ?? models[0];
      }
      if (Object.keys(repaired).length > 0) {
        dispatch({ type: "translationConfigured", payload: { ...translateRef.current, ...repaired } });
      }
    } catch (error) {
      setDiscovery(null);
      setDiscoveryError(error instanceof Error ? error.message : "Não foi possível listar os modelos.");
    } finally {
      setDiscovering(false);
    }
  }, [dispatch]);

  useEffect(() => {
    if (translate.mode === "noTokens") return;
    void refreshModels(engineUrl, translate.engineModel);
    // Sondagem só na entrada da etapa e na troca de servidor, nunca a cada
    // tecla do campo de modelo.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [translate.mode, engineUrl, refreshModels]);

  const projectDir = translate.scanJsonl ? parentDirectoryOf(translate.scanJsonl) : null;
  const selectPath = async (field: "outputDir", title: string, directory: boolean) => {
    // Abre na pasta do projeto: o seletor comecava na ultima pasta visitada,
    // que costuma ser a do jogo — justo a que o host recusa.
    const selection = await open({
      directory,
      multiple: false,
      title,
      ...(projectDir ? { defaultPath: projectDir } : {}),
    });
    if (typeof selection === "string") configure({ [field]: selection });
  };
  const onEvent = (event: JobEvent) => {
    if (event.event === "progress") dispatch({ type: "jobProgressed", jobId: event.jobId, completed: event.completed, total: event.total });
    if (event.event === "artifact") dispatch({ type: "jobArtifacted", jobId: event.jobId, kind: event.kind, path: event.path });
    if (event.event === "log") dispatch({ type: "jobEventLogged", jobId: event.jobId, level: event.level, message: event.message });
    if (event.event === "error") dispatch({ type: "jobFailed", jobId: event.jobId, message: event.message, recoverable: true });
    if (event.event === "finished") dispatch({ type: "jobFinished", jobId: event.jobId, outcome: event.outcome });
  };
  const engineOverrides = { ...(translate.engineUrl ? { engineUrl: translate.engineUrl } : {}), ...(translate.engineModel ? { engineModel: translate.engineModel } : {}) };
  const start = async () => {
    if (!translate.scanJsonl || !translate.outputDir.trim()) return;
    setStartError(null);
    try {
      const start = translate.mode === "noTokens"
        ? await startNoTokens({ scanJsonl: translate.scanJsonl, outputDir: translate.outputDir, engineName: "auto" }, onEvent)
        : translate.mode === "lowCost"
          ? await startLowCost({ scanJsonl: translate.scanJsonl, outputDir: translate.outputDir, chunkSize: translate.chunkSize, threshold: translate.threshold, ...engineOverrides }, onEvent)
          : await startTranslation({ scanJsonl: translate.scanJsonl, outputDir: translate.outputDir, mode: "translate", chunkSize: translate.chunkSize, ...engineOverrides }, onEvent);
      dispatch({
        type: "jobStarted",
        jobId: typeof start === "string" ? start : start.jobId,
        operation: translate.mode,
        ...(typeof start === "string" ? {} : { projectId: start.projectId }),
      });
    } catch (error) {
      // Falha ANTES de existir job: nao e "jobFailed". Despachar isso com o
      // id do job anterior fazia o reducer marcar a VARREDURA como falha
      // ("Operacao: scan error" com texto de traducao) e, quando nenhum job
      // existia, descartava a mensagem por completo. O erro pertence ao
      // formulario, entao fica ao lado do botao que o usuario apertou.
      setStartError(describeStartFailure(error));
    }
  };

  const models = discovery?.servers[0]?.models ?? [];
  const canPickFromList = models.length > 0 && !manualModel;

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
      <label>Pasta de saída<input value={translate.outputDir} readOnly aria-describedby="output-dir-hint" /></label><button type="button" onClick={() => selectPath("outputDir", "Selecione a pasta de saída", true)}>Selecionar pasta de saída</button>
      <p id="output-dir-hint">Recebe as cópias traduzidas e os relatórios, dentro da pasta do projeto. Não é a pasta do jogo — ela só é alterada na etapa Aplicar, com backup.</p>
      {translate.mode !== "noTokens" && <>
        <label>Tamanho do lote<input type="number" min="1" value={translate.chunkSize} onChange={(event) => configure({ chunkSize: Number(event.target.value) })} /></label>
        <label>URL do Ollama<input value={translate.engineUrl} onChange={(event) => configure({ engineUrl: event.target.value })} /></label>
        <label>Modelo Ollama
          {canPickFromList
            ? <select value={translate.engineModel} onChange={(event) => configure({ engineModel: event.target.value })}>
                {!models.includes(translate.engineModel) && <option value={translate.engineModel}>{translate.engineModel} (não instalado)</option>}
                {models.map((model) => <option key={model} value={model}>{model}</option>)}
              </select>
            : <input value={translate.engineModel} onChange={(event) => configure({ engineModel: event.target.value })} />}
        </label>
        <button type="button" onClick={() => void refreshModels(translate.engineUrl, translate.engineModel)} disabled={discovering}>
          {discovering ? "Procurando modelos..." : "Procurar modelos"}
        </button>
        {models.length > 0 && <button type="button" onClick={() => setManualModel((manual) => !manual)}>
          {manualModel ? "Escolher da lista" : "Digitar nome manualmente"}
        </button>}
        {discoveryError && <p role="alert">
          Nenhum modelo encontrado: {discoveryError}. Verifique se o Ollama está em execução (<code>ollama serve</code>) e se há um modelo instalado (<code>ollama pull qwen2.5:7b-instruct</code>).
        </p>}
        {!discoveryError && !discovering && models.length > 0 && <p role="status">{models.length} modelo(s) encontrado(s) em {discovery?.servers[0]?.baseUrl}.</p>}
      </>}
      {translate.mode === "lowCost" && <label>Limite de similaridade<input type="number" min="0" max="1" step="0.01" value={translate.threshold} onChange={(event) => configure({ threshold: Number(event.target.value) })} /></label>}
    </div>
    <button type="button" onClick={start} disabled={state.status === "running" || !translate.outputDir.trim()}>Iniciar tradução</button>
    {startError && <p role="alert">{startError}</p>}
  </section>;
}
