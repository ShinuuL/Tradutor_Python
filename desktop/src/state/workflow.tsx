/* eslint-disable react-refresh/only-export-components -- state API is intentionally colocated */
import {
  createContext,
  useEffect,
  useContext,
  useReducer,
  useRef,
  type Dispatch,
  type ReactNode,
} from "react";
import { isTauri } from "@tauri-apps/api/core";
import type {
  JobHistoryPage,
  JobOutcome,
  LogLevel,
  Operation,
  PersistenceHydration,
  RecentProjectReference,
  SafePreferences,
  ScanOptions,
  ScanRequest,
} from "../domain/contracts";
import { loadJobHistory, loadPersistedState, savePreferences } from "../ipc/client";

export type WorkflowStage = "prepare" | "translate" | "review" | "apply";
export type WorkflowStatus = "blocked" | "ready" | "running" | "completed" | "attention" | "error";

interface WorkflowJob {
  id: string;
  operation: Operation;
  projectId?: string;
  outcome?: JobOutcome;
}

interface WorkflowError {
  message: string;
  recoverable: boolean;
}

export type TranslationMode = "translate" | "noTokens" | "lowCost";

export interface PrepareFormState extends ScanRequest {
  scanPreset: string;
  scanOptions: ScanOptions;
}

export interface TranslationFormState {
  scanJsonl?: string;
  mode: TranslationMode;
  outputDir: string;
  chunkSize: number;
  threshold: number;
  engineUrl: string;
  engineModel: string;
}

export interface WorkflowLogEntry {
  level: LogLevel;
  message: string;
}

export interface WorkflowArtifact {
  kind: string;
  path: string;
}

export interface WorkflowReview {
  projectId: string;
  reportArtifactId?: string;
}

export interface WorkflowPersistenceState {
  hydrated: boolean;
  schemaVersion: number;
  preferences: SafePreferences;
  recentProjects: RecentProjectReference[];
  history: JobHistoryPage;
  editedPreferenceFields: Partial<Record<keyof SafePreferences, true>>;
  preferenceRevision: number;
  persistedPreferenceRevision: number;
  failedPreferenceRevision?: number;
}

export interface WorkflowState {
  activeStage: WorkflowStage;
  status: WorkflowStatus;
  prepare: PrepareFormState;
  translate: TranslationFormState;
  job?: WorkflowJob;
  progress?: { completed: number; total: number };
  error?: WorkflowError;
  logs: WorkflowLogEntry[];
  artifacts: WorkflowArtifact[];
  review?: WorkflowReview;
  persistence: WorkflowPersistenceState;
}

export type WorkflowAction =
  | { type: "prepareConfigured"; payload: ScanRequest & { scanPreset?: string } }
  | { type: "formConfigured"; prepare: PrepareFormState; translate: TranslationFormState }
  | { type: "translationConfigured"; payload: TranslationFormState }
  | { type: "scanCompleted"; scanJsonl: string }
  | { type: "reviewLoaded"; projectId: string; reportArtifactId: string }
  | { type: "persistenceHydrated"; payload: PersistenceHydration }
  | { type: "historyLoaded"; payload: JobHistoryPage }
  | { type: "preferencesPersisted"; revision: number }
  | { type: "preferencesPersistenceFailed"; revision: number }
  | { type: "stageSelected"; stage: WorkflowStage }
  | { type: "jobStarted"; jobId: string; operation: Operation; projectId?: string }
  | { type: "jobProgressed"; jobId: string; completed: number; total: number }
  | { type: "jobFinished"; jobId: string; outcome: JobOutcome }
  | { type: "jobFailed"; jobId: string; message: string; recoverable: boolean }
  | { type: "jobEventLogged"; jobId: string; level: LogLevel; message: string }
  | { type: "jobArtifacted"; jobId: string; kind: string; path: string }
  | { type: "jobCancelled"; jobId: string };

const EXTENDED_LENGTH_PREFIX = "\\\\?\\";
const EXTENDED_LENGTH_UNC_PREFIX = "\\\\?\\UNC\\";

/// O `canonicalize()` do Rust devolve caminhos com o prefixo de comprimento
/// estendido do Windows (`\\?\`), que vaza pelos eventos de artefato e
/// aparece na tela como se fosse defeito. O prefixo só importa para o SO
/// abrir caminhos acima de 260 caracteres; para exibir — e para devolver ao
/// host, que recanonicaliza — ele é ruído. A forma UNC (`\\?\UNC\servidor`)
/// precisa virar `\\servidor`, senão o caminho deixa de apontar para a rede.
export function toDisplayPath(rawPath: string): string {
  if (rawPath.startsWith(EXTENDED_LENGTH_UNC_PREFIX)) {
    return `\\\\${rawPath.slice(EXTENDED_LENGTH_UNC_PREFIX.length)}`;
  }
  if (rawPath.startsWith(EXTENDED_LENGTH_PREFIX)) {
    return rawPath.slice(EXTENDED_LENGTH_PREFIX.length);
  }
  return rawPath;
}

/// Caminhos chegam do host no formato nativo do Windows (barras invertidas),
/// mas um projeto importado pode trazer barras normais: os dois separadores
/// sao aceitos e o que predomina no caminho e reutilizado ao compor.
export function parentDirectoryOf(filePath: string): string | null {
  const lastSeparator = Math.max(filePath.lastIndexOf("\\"), filePath.lastIndexOf("/"));
  if (lastSeparator <= 0) return null;
  return filePath.slice(0, lastSeparator);
}

export function joinPath(directory: string, segment: string): string {
  const separator = directory.includes("\\") ? "\\" : "/";
  return `${directory.replace(/[\\/]+$/, "")}${separator}${segment}`;
}

export const initialWorkflowState: WorkflowState = {
  activeStage: "prepare",
  status: "blocked",
  prepare: { roots: [], outputBase: "", maxFileMb: 64, scanPreset: "completo", scanOptions: { extensions: [], context: 2, batchSize: 16, dedupe: true, skipPluginJs: true } },
  translate: { mode: "translate", outputDir: "", chunkSize: 16, threshold: 0.8, engineUrl: "http://localhost:11434/v1", engineModel: "" },
  logs: [],
  artifacts: [],
  persistence: {
    hydrated: false,
    schemaVersion: 0,
    preferences: {
      lastReportDirectory: null,
      engineUrl: "http://localhost:11434/v1",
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
    recentProjects: [],
    history: { entries: [], total: 0, page: 0, pageSize: 25, totalPages: 0 },
    editedPreferenceFields: {},
    preferenceRevision: 0,
    persistedPreferenceRevision: 0,
  },
};

export function canSelectStage(state: WorkflowState, stage: WorkflowStage): boolean {
  switch (stage) {
    case "prepare":
      return true;
    case "translate":
      return Boolean(state.translate.scanJsonl);
    case "review":
      // Um projeto vinculado libera Revisar sem job: e o caso de retomar um
      // resultado ja traduzido, em que nada foi executado nesta sessao. Sem
      // isso a etapa se fechava assim que o usuario saisse dela.
      return Boolean(state.review?.projectId)
        || state.job?.outcome === "needs_review"
        || state.job?.outcome === "succeeded";
    case "apply": {
      if (!state.review?.reportArtifactId) return false;
      const job = state.job;
      // Retomar um resultado ja traduzido nao executa job nenhum: vincula a
      // pasta, revisa e aplica. Exigir um job bem-sucedido NESTA sessao
      // trancava Aplicar justamente no fluxo em que ela e o objetivo. O
      // relatorio gerenciado registrado e a condicao real — prepare_apply
      // revalida a associacao e sela o resumo antes de qualquer escrita.
      if (!job) return true;
      // Com job em curso, a etapa acompanha apply/restore e espera o
      // termino bem-sucedido de qualquer coisa que regrave o relatorio.
      return ["apply", "restore"].includes(job.operation) || job.outcome === "succeeded";
    }
  }
}

interface WorkflowContextValue {
  state: WorkflowState;
  dispatch: Dispatch<WorkflowAction>;
}

const WorkflowContext = createContext<WorkflowContextValue | undefined>(undefined);

interface PersistenceLoaders {
  loadState: () => Promise<PersistenceHydration>;
  loadHistory: (request: { page: number; pageSize: number }) => Promise<JobHistoryPage>;
}

export function startPersistenceHydration(
  dispatch: Dispatch<WorkflowAction>,
  loaders: PersistenceLoaders = {
    loadState: loadPersistedState,
    loadHistory: loadJobHistory,
  },
): () => void {
  let active = true;
  void loaders.loadState()
    .then((payload) => {
      if (active) dispatch({ type: "persistenceHydrated", payload });
    })
    .catch(() => undefined);
  void loaders.loadHistory({ page: 0, pageSize: 25 })
    .then((payload) => {
      if (active) dispatch({ type: "historyLoaded", payload });
    })
    .catch(() => undefined);
  return () => {
    active = false;
  };
}

export function WorkflowProvider({
  children,
  hydrateOnMount = isTauri(),
}: {
  children: ReactNode;
  hydrateOnMount?: boolean;
}) {
  const [state, dispatch] = useReducer(workflowReducer, initialWorkflowState);
  const savingPreferenceRevision = useRef<number | undefined>(undefined);
  const providerMounted = useRef(true);

  useEffect(() => {
    providerMounted.current = true;
    return () => {
      providerMounted.current = false;
    };
  }, []);

  useEffect(() => {
    if (!hydrateOnMount) return;
    return startPersistenceHydration(dispatch);
  }, [hydrateOnMount]);

  useEffect(() => {
    const {
      hydrated,
      preferenceRevision,
      persistedPreferenceRevision,
      failedPreferenceRevision,
      preferences,
    } = state.persistence;
    if (
      !hydrateOnMount
      || !hydrated
      || savingPreferenceRevision.current !== undefined
      || preferenceRevision <= persistedPreferenceRevision
      || preferenceRevision === failedPreferenceRevision
    ) return;

    const revision = preferenceRevision;
    savingPreferenceRevision.current = revision;
    void savePreferences(preferences)
      .then(() => {
        savingPreferenceRevision.current = undefined;
        if (providerMounted.current) dispatch({ type: "preferencesPersisted", revision });
      })
      .catch(() => {
        savingPreferenceRevision.current = undefined;
        if (providerMounted.current) dispatch({ type: "preferencesPersistenceFailed", revision });
      });
  }, [hydrateOnMount, state.persistence]);

  return (
    <WorkflowContext.Provider value={{ state, dispatch }}>
      {children}
    </WorkflowContext.Provider>
  );
}

export function useWorkflow(): WorkflowContextValue {
  const context = useContext(WorkflowContext);
  if (!context) {
    throw new Error("useWorkflow must be used within WorkflowProvider");
  }
  return context;
}

export function workflowReducer(state: WorkflowState, action: WorkflowAction): WorkflowState {
  switch (action.type) {
    case "prepareConfigured": {
      const prepare = {
        ...state.prepare,
        ...action.payload,
        scanPreset: action.payload.scanPreset ?? state.prepare.scanPreset,
      };
      return withPreferenceEdits({ ...state, prepare, status: "ready", error: undefined }, prepare, state.translate);
    }
    case "formConfigured":
      return withPreferenceEdits(
        { ...state, prepare: action.prepare, translate: action.translate, status: "ready", error: undefined },
        action.prepare,
        action.translate,
      );
    case "translationConfigured":
      return withPreferenceEdits(
        { ...state, translate: action.payload, status: "ready", error: undefined },
        state.prepare,
        action.payload,
      );
    case "scanCompleted": {
      // A saida precisa ficar DENTRO do projeto gerenciado (o host recusa
      // qualquer outro caminho com OutsideProject). Deixar o campo vazio
      // convidava a apontar a pasta do jogo, que so pode ser escrita na
      // etapa Aplicar, com backup e aprovacao. Uma saida ja valida ao lado
      // do scan remove esse convite; escolha anterior do usuario mandada.
      const scanJsonl = toDisplayPath(action.scanJsonl);
      const projectDir = parentDirectoryOf(scanJsonl);
      const suggestedOutput = projectDir === null
        ? state.translate.outputDir
        : joinPath(projectDir, "traduzido");
      return {
        ...state,
        activeStage: "translate",
        status: "ready",
        translate: {
          ...state.translate,
          scanJsonl,
          outputDir: state.translate.outputDir.trim() === ""
            ? suggestedOutput
            : state.translate.outputDir,
        },
      };
    }
    case "reviewLoaded":
      return {
        ...state,
        review: {
          projectId: action.projectId,
          reportArtifactId: action.reportArtifactId,
        },
      };
    case "persistenceHydrated": {
      const preferences = mergeHydratedPreferences(
        state.persistence.preferences,
        safePreferencesFrom(action.payload.preferences),
        state.persistence.editedPreferenceFields,
      );
      return {
        ...state,
        prepare: {
          ...state.prepare,
          outputBase: preferences.lastReportDirectory ?? state.prepare.outputBase,
          maxFileMb: preferences.maxFileMb,
          scanPreset: preferences.scanPreset,
          scanOptions: {
            ...state.prepare.scanOptions,
            context: preferences.scanContext,
            batchSize: preferences.scanBatchSize,
            dedupe: preferences.dedupe,
            skipPluginJs: preferences.skipPluginJs,
          },
        },
        translate: {
          ...state.translate,
          mode: preferences.translationMode,
          chunkSize: preferences.chunkSize,
          threshold: preferences.lowCostThreshold,
          engineUrl: preferences.engineUrl,
          engineModel: preferences.engineModel,
        },
        persistence: {
          ...state.persistence,
          hydrated: true,
          schemaVersion: action.payload.schemaVersion,
          preferences,
          recentProjects: action.payload.recentProjects.map(({ projectId, projectDirectory }) => ({
            projectId,
            projectDirectory,
          })),
        },
      };
    }
    case "historyLoaded":
      return {
        ...state,
        persistence: {
          ...state.persistence,
          history: historyPageFrom(action.payload),
        },
      };
    case "preferencesPersisted":
      if (action.revision <= state.persistence.persistedPreferenceRevision) return state;
      return {
        ...state,
        error: state.persistence.failedPreferenceRevision === action.revision
          ? undefined
          : state.error,
        persistence: {
          ...state.persistence,
          persistedPreferenceRevision: action.revision,
          failedPreferenceRevision: undefined,
        },
      };
    case "preferencesPersistenceFailed":
      if (action.revision <= state.persistence.persistedPreferenceRevision) return state;
      return {
        ...state,
        error: {
          message: "Não foi possível salvar as preferências.",
          recoverable: true,
        },
        persistence: {
          ...state.persistence,
          failedPreferenceRevision: action.revision,
        },
      };
    case "stageSelected":
      return canSelectStage(state, action.stage)
        ? { ...state, activeStage: action.stage }
        : state;
    case "jobStarted":
      if (state.job && !state.job.outcome) return state;
      return {
        ...state,
        status: "running",
        job: {
          id: action.jobId,
          operation: action.operation,
          ...(action.projectId ? { projectId: action.projectId } : {}),
        },
        review: ["scan", "noTokens"].includes(action.operation) ? undefined : state.review,
        progress: undefined,
        error: undefined,
        logs: [],
        artifacts: [],
      };
    case "jobProgressed":
      if (state.job?.id !== action.jobId) return state;
      return { ...state, progress: { completed: action.completed, total: action.total } };
    case "jobFinished": {
      if (state.job?.id !== action.jobId) return state;
      const status = action.outcome === "needs_review"
        ? "attention"
        : action.outcome === "succeeded"
          ? "completed"
          : action.outcome === "cancelled"
            ? "ready"
            : "error";
      return {
        ...state,
        activeStage: action.outcome === "needs_review" || shouldOpenReview(state.job, action.outcome) ? "review" : state.activeStage,
        status,
        job: { ...state.job, outcome: action.outcome },
        review: shouldOpenReview(state.job, action.outcome)
          ? state.job.projectId ? { projectId: state.job.projectId } : undefined
          : state.review,
        error: action.outcome === "failed"
          ? state.error ?? { message: "A operação falhou.", recoverable: true }
          : state.error,
      };
    }
    case "jobFailed":
      if (state.job?.id !== action.jobId) return state;
      return {
        ...state,
        status: "error",
        job: { ...state.job, outcome: "failed" },
        error: { message: action.message, recoverable: action.recoverable },
      };
    case "jobEventLogged":
      if (state.job?.id !== action.jobId) return state;
      return { ...state, logs: [...state.logs, { level: action.level, message: action.message }] };
    case "jobArtifacted":
      if (state.job?.id !== action.jobId) return state;
      return { ...state, artifacts: [...state.artifacts, { kind: action.kind, path: toDisplayPath(action.path) }] };
    case "jobCancelled":
      if (state.job?.id !== action.jobId) return state;
      return { ...state, status: "ready", job: { ...state.job, outcome: "cancelled" } };
  }
}

function safePreferencesFrom(preferences: SafePreferences): SafePreferences {
  return {
    lastReportDirectory: preferences.lastReportDirectory,
    engineUrl: preferences.engineUrl,
    engineModel: preferences.engineModel,
    scanPreset: preferences.scanPreset,
    maxFileMb: preferences.maxFileMb,
    scanContext: preferences.scanContext,
    scanBatchSize: preferences.scanBatchSize,
    dedupe: preferences.dedupe,
    skipPluginJs: preferences.skipPluginJs,
    translationMode: preferences.translationMode,
    chunkSize: preferences.chunkSize,
    lowCostThreshold: preferences.lowCostThreshold,
  };
}

function preferencesFromForms(prepare: PrepareFormState, translate: TranslationFormState): SafePreferences {
  return {
    lastReportDirectory: prepare.outputBase.trim() ? prepare.outputBase : null,
    engineUrl: translate.engineUrl,
    engineModel: translate.engineModel,
    scanPreset: prepare.scanPreset,
    maxFileMb: prepare.maxFileMb,
    scanContext: prepare.scanOptions.context,
    scanBatchSize: prepare.scanOptions.batchSize,
    dedupe: prepare.scanOptions.dedupe,
    skipPluginJs: prepare.scanOptions.skipPluginJs,
    translationMode: translate.mode,
    chunkSize: translate.chunkSize,
    lowCostThreshold: translate.threshold,
  };
}

function withPreferenceEdits(
  state: WorkflowState,
  prepare: PrepareFormState,
  translate: TranslationFormState,
): WorkflowState {
  const preferences = preferencesFromForms(prepare, translate);
  const editedPreferenceFields = { ...state.persistence.editedPreferenceFields };
  let changed = false;
  for (const key of Object.keys(preferences) as (keyof SafePreferences)[]) {
    if (!Object.is(preferences[key], state.persistence.preferences[key])) {
      editedPreferenceFields[key] = true;
      changed = true;
    }
  }
  if (!changed) return state;
  return {
    ...state,
    persistence: {
      ...state.persistence,
      preferences,
      editedPreferenceFields,
      preferenceRevision: state.persistence.preferenceRevision + 1,
    },
  };
}

function mergeHydratedPreferences(
  local: SafePreferences,
  hydrated: SafePreferences,
  edited: Partial<Record<keyof SafePreferences, true>>,
): SafePreferences {
  const merged = { ...hydrated };
  for (const key of Object.keys(edited) as (keyof SafePreferences)[]) {
    if (edited[key]) Object.assign(merged, { [key]: local[key] });
  }
  return merged;
}

function historyPageFrom(page: JobHistoryPage): JobHistoryPage {
  return {
    entries: page.entries.map((entry) => ({
      jobId: entry.jobId,
      operation: entry.operation,
      outcome: entry.outcome,
      exitCode: entry.exitCode,
      interrupted: entry.interrupted,
      recordedAtUnixMs: entry.recordedAtUnixMs,
      artifactIds: [...entry.artifactIds],
    })),
    total: page.total,
    page: page.page,
    pageSize: page.pageSize,
    totalPages: page.totalPages,
  };
}

function shouldOpenReview(job: WorkflowJob, outcome: JobOutcome): boolean {
  return Boolean(job.projectId)
    && (outcome === "needs_review" || outcome === "succeeded")
    && ["translate", "noTokens", "lowCost", "retry"].includes(job.operation);
}
