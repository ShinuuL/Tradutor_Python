import type { WorkflowStatus } from "../state/workflow";

const labels: Record<Extract<WorkflowStatus, "attention" | "error" | "ready" | "completed">, string> = {
  attention: "Atenção",
  error: "Erro",
  ready: "Pronto",
  completed: "Concluído",
};

const icons = { attention: "!", error: "×", ready: "i", completed: "✓" };

export function StatusBanner({ variant, message }: { variant: keyof typeof labels; message: string }) {
  return (
    <div className={`status-banner status-banner--${variant}`} role="status">
      <span aria-hidden="true">{icons[variant]}</span>
      <strong>{labels[variant]}</strong>
      <span>{message}</span>
    </div>
  );
}
