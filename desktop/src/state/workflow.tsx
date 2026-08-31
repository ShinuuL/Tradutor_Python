/* eslint-disable react-refresh/only-export-components -- state API is intentionally colocated */
import {
  createContext,
  useContext,
  useReducer,
  type Dispatch,
  type ReactNode,
} from "react";
import type { JobOutcome, Operation, ScanRequest } from "../domain/contracts";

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

export interface WorkflowState {
  activeStage: WorkflowStage;
  status: WorkflowStatus;
  prepare: ScanRequest;
  translate: { scanJsonl?: string };
  job?: WorkflowJob;
  progress?: { completed: number; total: number };
  error?: WorkflowError;
}

export type WorkflowAction =
  | { type: "prepareConfigured"; payload: ScanRequest }
  | { type: "scanCompleted"; scanJsonl: string }
  | { type: "stageSelected"; stage: WorkflowStage }
  | { type: "jobStarted"; jobId: string; operation: Operation }
  | { type: "jobProgressed"; jobId: string; completed: number; total: number }
  | { type: "jobFinished"; jobId: string; outcome: JobOutcome }
  | { type: "jobFailed"; jobId: string; message: string; recoverable: boolean }
  | { type: "jobCancelled"; jobId: string };

export const initialWorkflowState: WorkflowState = {
  activeStage: "prepare",
  status: "blocked",
  prepare: { roots: [], outputBase: "", maxFileMb: 64 },
  translate: {},
};

interface WorkflowContextValue {
  state: WorkflowState;
  dispatch: Dispatch<WorkflowAction>;
}

const WorkflowContext = createContext<WorkflowContextValue | undefined>(undefined);

export function WorkflowProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(workflowReducer, initialWorkflowState);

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
      return { ...state, prepare: action.payload, status: "ready", error: undefined };
    case "scanCompleted":
      return {
        ...state,
        activeStage: "translate",
        status: "ready",
        translate: { ...state.translate, scanJsonl: action.scanJsonl },
      };
    case "stageSelected":
      return { ...state, activeStage: action.stage };
    case "jobStarted":
      return {
        ...state,
        status: "running",
        job: { id: action.jobId, operation: action.operation },
        progress: undefined,
        error: undefined,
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
    case "jobCancelled":
      if (state.job?.id !== action.jobId) return state;
      return { ...state, status: "ready", job: { ...state.job, outcome: "cancelled" } };
  }
}
