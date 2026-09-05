import { open } from "@tauri-apps/plugin-dialog";
import { useState } from "react";
import type { AdapterDetection, JobEvent, ScanOptions } from "../../domain/contracts";
import { detectAdapter, linkExistingTranslation, startScan } from "../../ipc/client";
import { useWorkflow } from "../../state/workflow";

// O extrator aplicava `context` como corte de CARACTERES do texto a traduzir,
// e estes presets mandavam 1..8: toda origem virava um fragmento, que o
// applier depois substituia dentro de palavras maiores. A opção não é mais
// enviada ao worker nem editável na tela; o campo sobrevive no contrato só
// para não invalidar preferências já gravadas, com um valor único e inerte.
const OBSOLETE_SCAN_CONTEXT = 180;

const presets: Record<string, ScanOptions> = {
  rapido: { context: OBSOLETE_SCAN_CONTEXT, extensions: [".rpy", ".json"], batchSize: 32, dedupe: true, skipPluginJs: true },
  completo: { context: OBSOLETE_SCAN_CONTEXT, extensions: [".rpy", ".json", ".ks", ".txt"], batchSize: 16, dedupe: true, skipPluginJs: true },
  jogaveis: { context: OBSOLETE_SCAN_CONTEXT, extensions: [".rpy", ".json", ".ks"], batchSize: 16, dedupe: true, skipPluginJs: true },
  auditoria: { context: OBSOLETE_SCAN_CONTEXT, extensions: [".rpy", ".json", ".ks", ".txt", ".csv"], batchSize: 8, dedupe: false, skipPluginJs: false },
};

function csvToExtensions(value: string): string[] {
  return value.split(",").map((item) => item.trim()).filter(Boolean);
}

function extensionsToCsv(value: string[]): string {
  return value.join(", ");
}

export function PrepareStage() {
  const { state, dispatch } = useWorkflow();
  const [detections, setDetections] = useState<Record<string, AdapterDetection>>({});
  const [validationMessage, setValidationMessage] = useState("");
  const { prepare } = state;

  const configure = (changes: Partial<typeof prepare>) => {
    dispatch({ type: "prepareConfigured", payload: { ...prepare, ...changes } });
  };
  const configureOptions = (changes: Partial<ScanOptions>) => configure({ scanOptions: { ...prepare.scanOptions, ...changes } });
  const onEvent = (event: JobEvent) => {
    if (event.event === "progress") dispatch({ type: "jobProgressed", jobId: event.jobId, completed: event.completed, total: event.total });
    if (event.event === "artifact") {
      dispatch({ type: "jobArtifacted", jobId: event.jobId, kind: event.kind, path: event.path });
      if (event.path.toLowerCase().endsWith(".jsonl")) dispatch({ type: "scanCompleted", scanJsonl: event.path });
    }
    if (event.event === "log") dispatch({ type: "jobEventLogged", jobId: event.jobId, level: event.level, message: event.message });
    if (event.event === "error") dispatch({ type: "jobFailed", jobId: event.jobId, message: event.message, recoverable: true });
    if (event.event === "finished") dispatch({ type: "jobFinished", jobId: event.jobId, outcome: event.outcome });
  };

  const addGameFolder = async () => {
    const selection = await open({ directory: true, multiple: true, title: "Selecione as pastas dos jogos" });
    const roots = Array.isArray(selection) ? selection : selection ? [selection] : [];
    const newRoots = roots.filter((root) => !prepare.roots.includes(root));
    if (newRoots.length === 0) return;
    configure({ roots: [...prepare.roots, ...newRoots] });
    await Promise.all(newRoots.map(async (root) => {
      try {
        const detection = await detectAdapter(root);
        setDetections((current) => ({ ...current, [root]: detection }));
      } catch {
        setDetections((current) => ({ ...current, [root]: { engine: "unknown", adapter: "FallbackAdapter", metadata: {} } }));
      }
    }));
  };

  const selectOutputBase = async () => {
    const selection = await open({ directory: true, multiple: false, title: "Selecione o destino do relatório" });
    if (typeof selection === "string") configure({ outputBase: selection });
  };

  const openExistingScan = async () => {
    try {
      const selection = await open({
        directory: false,
        multiple: false,
        title: "Selecione uma varredura existente",
        filters: [{ name: "Varredura JSONL", extensions: ["jsonl"] }],
      });
      if (typeof selection !== "string") return;
      if (!selection.toLowerCase().endsWith(".jsonl")) {
        setValidationMessage("Selecione o arquivo .jsonl da varredura.");
        return;
      }
      dispatch({ type: "translationConfigured", payload: { ...state.translate, outputDir: "" } });
      dispatch({ type: "scanCompleted", scanJsonl: selection });
    } catch {
      setValidationMessage("Não foi possível abrir a varredura existente. Tente novamente.");
    }
  };

  const resumeTranslatedFolder = async () => {
    try {
      const selection = await open({
        directory: true,
        multiple: false,
        title: "Selecione a pasta traduzido já gerada",
      });
      if (typeof selection !== "string") return;
      const linked = await linkExistingTranslation({ translatedDir: selection });
      dispatch({ type: "reviewLoaded", projectId: linked.projectId, reportArtifactId: linked.reportArtifactId });
      dispatch({ type: "stageSelected", stage: "review" });
    } catch (error) {
      // O host recusa pasta com outro nome, projeto fora do diretorio
      // gerenciado e varredura ausente ou ambigua. O motivo vem dele e e o
      // que diz ao usuario qual das tres coisas corrigir, entao e repassado.
      const detail = error instanceof Error ? error.message : "";
      setValidationMessage(detail.trim() === ""
        ? "Não foi possível vincular a pasta traduzida. Confirme que ela se chama traduzido e fica dentro da pasta do projeto."
        : `Não foi possível vincular a pasta traduzida: ${detail}`);
    }
  };

  const submit = async () => {
    if (prepare.roots.length === 0 || !prepare.outputBase.trim()) {
      setValidationMessage("Selecione ao menos uma pasta de jogo e um destino para o relatório.");
      return;
    }
    if (prepare.maxFileMb <= 0 || prepare.scanOptions.batchSize < 1) {
      setValidationMessage("Os limites numéricos devem ser maiores que zero.");
      return;
    }
    setValidationMessage("");
    try {
      const jobId = await startScan({
        roots: prepare.roots,
        outputBase: prepare.outputBase,
        maxFileMb: prepare.maxFileMb,
        scanOptions: prepare.scanOptions,
      }, onEvent);
      dispatch({ type: "jobStarted", jobId, operation: "scan" });
    } catch {
      setValidationMessage("Não foi possível iniciar a varredura. Tente novamente.");
    }
  };

  return (
    <section className="stage-form" aria-labelledby="prepare-stage-title">
      <h2 id="prepare-stage-title">Preparar</h2>
      <div className="resume-actions">
        <button type="button" onClick={() => void openExistingScan()} disabled={state.status === "running"}>Usar varredura existente</button>
        <button type="button" onClick={() => void resumeTranslatedFolder()} disabled={state.status === "running"}>Retomar resultado já traduzido</button>
      </div>
      <p className="persistent-notice" role="status">A varredura é somente leitura e não modifica arquivos do jogo.</p>
      <div className="field-group">
        <label htmlFor="game-roots">Pastas de jogo</label>
        <textarea id="game-roots" value={prepare.roots.join("\n")} readOnly rows={Math.max(2, prepare.roots.length)} />
        <button type="button" onClick={addGameFolder} disabled={state.status === "running"}>Adicionar pasta de jogo</button>
      </div>
      {prepare.roots.map((root) => {
        const detection = detections[root];
        return detection ? <article className="adapter-result" key={root}><strong>{root}</strong><p>{detection.engine === "unknown" ? "Engine não reconhecida; usando fallback explícito." : `Engine detectada: ${detection.engine}`}</p><p>Adapter: {detection.adapter}</p><pre>{JSON.stringify(detection.metadata, null, 2)}</pre></article> : null;
      })}
      <div className="field-group">
        <label htmlFor="report-output">Destino do relatório</label>
        <input id="report-output" value={prepare.outputBase} readOnly />
        <button type="button" onClick={selectOutputBase} disabled={state.status === "running"}>Selecionar destino do relatório</button>
      </div>
      <div className="preset-row" aria-label="Presets da varredura">
        {Object.entries(presets).map(([name, options]) => <button key={name} type="button" onClick={() => configure({ scanPreset: name, scanOptions: options })}>{name[0]?.toUpperCase()}{name.slice(1)}</button>)}
      </div>
      <details>
        <summary>Opções avançadas</summary>
        <div className="form-grid">
          <label>Extensões<input value={extensionsToCsv(prepare.scanOptions.extensions)} onChange={(event) => configureOptions({ extensions: csvToExtensions(event.target.value) })} placeholder=".rpy, .json" /></label>
          <label>Tamanho máximo (MB)<input type="number" min="1" value={prepare.maxFileMb} onChange={(event) => configure({ maxFileMb: Number(event.target.value) })} /></label>
          <label>Tamanho do lote<input type="number" min="1" max="10000" value={prepare.scanOptions.batchSize} onChange={(event) => configureOptions({ batchSize: Number(event.target.value) })} /></label>
          <label><input type="checkbox" checked={prepare.scanOptions.dedupe} onChange={(event) => configureOptions({ dedupe: event.target.checked })} /> Deduplicar textos</label>
          <label><input type="checkbox" checked={prepare.scanOptions.skipPluginJs} onChange={(event) => configureOptions({ skipPluginJs: event.target.checked })} /> Proteger plugins JavaScript</label>
        </div>
      </details>
      {validationMessage && <p role="alert">{validationMessage}</p>}
      <button type="button" onClick={submit} disabled={state.status === "running"}>Iniciar varredura</button>
    </section>
  );
}
