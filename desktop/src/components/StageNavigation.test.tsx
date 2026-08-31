import { fireEvent, render, screen } from "@testing-library/react";
import { StageNavigation } from "./StageNavigation";

test("prevents activation of a blocked future stage while identifying the active step", () => {
  const onStageSelect = vi.fn();

  render(
    <StageNavigation
      activeStage="prepare"
      stages={[
        { id: "prepare", label: "Preparar", status: "blocked", selectable: true },
        { id: "translate", label: "Traduzir", status: "blocked", selectable: false },
        { id: "review", label: "Revisar", status: "blocked", selectable: false },
        { id: "apply", label: "Aplicar", status: "blocked", selectable: false },
      ]}
      onStageSelect={onStageSelect}
    />,
  );

  const prepare = screen.getByRole("button", { name: /Preparar/ });
  const translate = screen.getByRole("button", { name: /Traduzir/ });

  expect(screen.getByRole("navigation", { name: "Etapas do fluxo" })).toBeInTheDocument();
  expect(prepare).toHaveAttribute("aria-current", "step");
  expect(translate).toBeDisabled();
  expect(translate).toHaveTextContent("Bloqueada");

  fireEvent.click(translate);

  expect(onStageSelect).not.toHaveBeenCalled();
});

test("allows returning to an available earlier stage", () => {
  const onStageSelect = vi.fn();

  render(
    <StageNavigation
      activeStage="translate"
      stages={[
        { id: "prepare", label: "Preparar", status: "completed", selectable: true },
        { id: "translate", label: "Traduzir", status: "ready", selectable: true },
      ]}
      onStageSelect={onStageSelect}
    />,
  );

  fireEvent.click(screen.getByRole("button", { name: /Preparar/ }));

  expect(onStageSelect).toHaveBeenCalledWith("prepare");
});
