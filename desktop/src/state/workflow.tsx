/* eslint-disable react-refresh/only-export-components -- state API is intentionally colocated */
import {
  createContext,
  useEffect,
  useContext,
  useReducer,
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
import { loadJobHistory, loadPersistedState } from "../ipc/client";

export type WorkflowStage = "prepare" | "translate" | "review" | "apply";
export type WorkflowStatus = "blocked" | "ready" | "running" | "completed" | "attention" | "error";

interface WorkflowJob {
  id: string;
  operation: Operation;
  outcome?: JobOutcome;
}

interface WorkflowError {
  message: string;
  recoverable: boolean;
}

export type TranslationMode = "translate" | "noTokens" | "lowCost";

export interface PrepareFormState extends ScanRequest {
  scanOptions: ScanOptions;
}

export interface TranslationFormState {
  scanJsonl?: string;
  mode: TranslationMode;
  outputDir: string;
  chunkSize: number;
  threshold: number;
  gameTm: string;
  globalTm: string;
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
  reportArtifactId: string;
}

export interface WorkflowPersistenceState {
  hydrated: boolean;
  schemaVersion: number;
  preferences: SafePreferences;
  recentProjects: RecentProjectReference[];
  history: JobHistoryPage;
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
  | { type: "prepareConfigured"; payload: ScanRequest }
  | { type: "formConfigured"; prepare: PrepareFormState; translate: TranslationFormState }
  | { type: "translationConfigured"; payload: TranslationFormState }
  | { type: "scanCompleted"; scanJsonl: string }
  | { type: "reviewLoaded"; projectId: string; reportArtifactId: string }
  | { type: "persistenceHydrated"; payload: PersistenceHydration }
  | { type: "historyLoaded"; payload: JobHistoryPage }
  | { type: "stageSelected"; stage: WorkflowStage }
  | { type: "jobStarted"; jobId: string; operation: Operation }
  | { type: "jobProgressed"; jobId: string; completed: number; total: number }
  | { type: "jobFinished"; jobId: string; outcome: JobOutcome }
  | { type: "jobFailed"; jobId: string; message: string; recoverable: boolean }
  | { type: "jobEventLogged"; jobId: string; level: LogLevel; message: string }
  | { type: "jobArtifacted"; jobId: string; kind: string; path: string }
  | { type: "jobCancelled"; jobId: string };

export const initialWorkflowState: WorkflowState = {
  activeStage: "prepare",
  status: "blocked",
  prepare: { roots: [], outputBase: "", maxFileMb: 64, scanOptions: { extensions: [], context: 2, batchSize: 16, dedupe: true, skipPluginJs: true } },
  translate: { mode: "translate", outputDir: "", chunkSize: 16, threshold: 0.8, gameTm: "", globalTm: "", engineUrl: "http://localhost:11434", engineModel: "" },
  logs: [],
  artifacts: [],
  persistence: {
    hydrated: false,
    schemaVersion: 0,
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
    recentProjects: [],
    history: { entries: [], total: 0, page: 0, pageSize: 25, totalPages: 0 },
  },
};

export function canSelectStage(state: WorkflowState, stage: WorkflowStage): boolean {
  switch (stage) {
    case "prepare":
      return true;
    case "translate":
      return Boolean(state.translate.scanJsonl);
    case "review":
      return state.job?.outcome === "needs_review" || state.job?.outcome === "succeeded";
    case "apply":
      return false;
  }
}

interface WorkflowContextValue {
  state: WorkflowState;
  dispatch: Dispatch<WorkflowAction>;
}

const WorkflowContext = createContext<WorkflowContextValue | undefined>(undefined);

export function WorkflowProvider({
  children,
  hydrateOnMount = isTauri(),
}: {
  children: ReactNode;
  hydrateOnMount?: boolean;
}) {
  const [state, dispatch] = useReducer(workflowReducer, initialWorkflowState);

  useEffect(() => {
    if (!hydrateOnMount) return;
    let active = true;
    void loadPersistedState()
      .then((payload) => {
        if (active) dispatch({ type: "persistenceHydrated", payload });
      })
      .catch(() => undefined);
    void loadJobHistory({ page: 0, pageSize: 25 })
      .then((payload) => {
        if (active) dispatch({ type: "historyLoaded", payload });
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [hydrateOnMount]);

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
    case "prepareConfigured":
      return { ...state, prepare: { ...state.prepare, ...action.payload }, status: "ready", error: undefined };
    case "formConfigured":
      return { ...state, prepare: action.prepare, translate: action.translate, status: "ready", error: undefined };
    case "translationConfigured":
      return { ...state, translate: action.payload, status: "ready", error: undefined };
    case "scanCompleted":
      return {
        ...state,
        activeStage: "translate",
        status: "ready",
        translate: { ...state.translate, scanJsonl: action.scanJsonl },
      };
    case "reviewLoaded":
      return {
        ...state,
        review: {
          projectId: action.projectId,
          reportArtifactId: action.reportArtifactId,
        },
      };
    case "persistenceHydrated": {
      const preferences = safePreferencesFrom(action.payload.preferences);
      return {
        ...state,
        prepare: {
          ...state.prepare,
          outputBase: preferences.lastReportDirectory ?? state.prepare.outputBase,
          maxFileMb: preferences.maxFileMb,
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
    case "stageSelected":
      return canSelectStage(state, action.stage)
        ? { ...state, activeStage: action.stage }
        : state;
    case "jobStarted":
      if (state.job && !state.job.outcome) return state;
      return {
        ...state,
        status: "running",
        job: { id: action.jobId, operation: action.operation },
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
        activeStage: action.outcome === "needs_review" ? "review" : state.activeStage,
        status,
        job: { ...state.job, outcome: action.outcome },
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
      return { ...state, artifacts: [...state.artifacts, { kind: action.kind, path: action.path }] };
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
