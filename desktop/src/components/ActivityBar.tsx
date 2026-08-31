import type { WorkflowStatus } from "../state/workflow";
import { JobProgress } from "./JobProgress";

interface ActivityBarProps {
  operation: string;
  status: WorkflowStatus;
  completed: number;
  total?: number;
  onCancel: () => void;
}

export function ActivityBar({ operation, status, completed, total, onCancel }: ActivityBarProps) {
  const statusLabel = status === "running" ? "Em andamento" : status === "ready" ? "Pronto" : status;

  return (
    <section className="activity-bar" aria-label="Atividade atual">
      <strong>{operation}</strong>
      <span>{statusLabel}</span>
      <JobProgress completed={completed} total={total} />
      {status === "running" && <button type="button" onClick={onCancel}>Cancelar operação</button>}
    </section>
  );
}
