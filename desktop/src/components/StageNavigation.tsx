import type { WorkflowStage, WorkflowStatus } from "../state/workflow";

interface StageItem {
  id: WorkflowStage;
  label: string;
  status: WorkflowStatus;
  selectable: boolean;
}

interface StageNavigationProps {
  activeStage: WorkflowStage;
  stages: StageItem[];
  onStageSelect: (stage: WorkflowStage) => void;
}

const statusDetails: Record<WorkflowStatus, { icon: string; label: string }> = {
  blocked: { icon: "⊘", label: "Bloqueada" },
  ready: { icon: "○", label: "Pronta" },
  running: { icon: "◌", label: "Em andamento" },
  completed: { icon: "✓", label: "Concluída" },
  attention: { icon: "!", label: "Atenção" },
  error: { icon: "×", label: "Erro" },
};

export function StageNavigation({ activeStage, stages, onStageSelect }: StageNavigationProps) {
  return (
    <nav aria-label="Etapas do fluxo">
      <ol className="stage-navigation">
        {stages.map((stage) => {
          const details = statusDetails[stage.status];

          return (
            <li key={stage.id}>
              <button
                type="button"
                aria-current={stage.id === activeStage ? "step" : undefined}
                disabled={!stage.selectable}
                onClick={() => onStageSelect(stage.id)}
              >
                <span aria-hidden="true">{details.icon}</span>
                <span>{stage.label}</span>
                <span>{details.label}</span>
              </button>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
