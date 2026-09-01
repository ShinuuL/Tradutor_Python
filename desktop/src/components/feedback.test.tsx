import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { ActivityBar } from "./ActivityBar";
import { ConfirmDialog } from "./ConfirmDialog";
import { InfoTooltip } from "./InfoTooltip";
import { JobProgress } from "./JobProgress";
import { LogPanel } from "./LogPanel";
import { StatusBanner } from "./StatusBanner";

test("communicates banner state with an icon and text", () => {
  render(<StatusBanner variant="error" message="O sidecar não está disponível." />);

  expect(screen.getByRole("status")).toHaveTextContent("Erro");
  expect(screen.getByRole("status")).toHaveTextContent("O sidecar não está disponível.");
});

test("uses native progress only when a total is known", () => {
  const { rerender } = render(<JobProgress completed={3} total={8} />);

  expect(screen.getByRole("progressbar")).toHaveAttribute("value", "3");
  expect(screen.getByText("3 de 8 itens processados")).toBeInTheDocument();

  rerender(<JobProgress completed={3} />);

  expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  expect(screen.getByText("3 itens processados; total ainda desconhecido")).toBeInTheDocument();
});

test("only offers cancellation while a job is running", () => {
  const onCancel = vi.fn();
  const { rerender } = render(
    <ActivityBar operation="Varredura" status="ready" completed={0} onCancel={onCancel} />,
  );

  expect(screen.queryByRole("button", { name: "Cancelar operação" })).not.toBeInTheDocument();

  rerender(<ActivityBar operation="Varredura" status="running" completed={4} total={10} onCancel={onCancel} />);
  fireEvent.click(screen.getByRole("button", { name: "Cancelar operação" }));

  expect(onCancel).toHaveBeenCalledOnce();
  expect(screen.getByText("Em andamento")).toBeInTheDocument();
});

test("keeps technical activity polite and terminal errors urgent", () => {
  render(
    <LogPanel
      entries={[{ level: "info", message: "Relatório criado" }]}
      terminalError="O processo terminou com erro. Tente novamente."
    />,
  );

  expect(screen.getByRole("log")).toHaveAttribute("aria-live", "polite");
  expect(screen.getByRole("log")).toHaveTextContent("Relatório criado");
  expect(screen.getByRole("alert")).toHaveTextContent("O processo terminou com erro. Tente novamente.");
});

test("opens tooltip on focus and closes it with Escape", () => {
  render(
    <InfoTooltip content="A varredura apenas lê os arquivos do jogo.">
      <button type="button">Sobre a varredura</button>
    </InfoTooltip>,
  );

  const trigger = screen.getByRole("button", { name: "Sobre a varredura" });
  fireEvent.focus(trigger);

  expect(screen.getByRole("tooltip")).toHaveTextContent("A varredura apenas lê os arquivos do jogo.");

  fireEvent.keyDown(trigger, { key: "Escape" });

  expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
});

test("opens tooltip when the trigger is hovered", async () => {
  render(
    <InfoTooltip content="A varredura apenas lê os arquivos do jogo.">
      <button type="button">Ajuda sobre a varredura</button>
    </InfoTooltip>,
  );

  fireEvent.pointerMove(screen.getByRole("button", { name: "Ajuda sobre a varredura" }), { pointerType: "mouse" });

  await waitFor(() => expect(screen.getByRole("tooltip")).toHaveTextContent("A varredura apenas lê os arquivos do jogo."));
});

test("restores focus to the dialog trigger when dismissed", async () => {
  function DialogFixture() {
    const [open, setOpen] = useState(false);

    return (
      <ConfirmDialog
        open={open}
        onOpenChange={setOpen}
        triggerLabel="Cancelar varredura"
        title="Cancelar a varredura?"
        description="Os artefatos parciais serão preservados."
        confirmLabel="Cancelar agora"
        onConfirm={vi.fn()}
      />
    );
  }

  render(
    <DialogFixture />,
  );

  const trigger = screen.getByRole("button", { name: "Cancelar varredura" });
  fireEvent.click(trigger);

  expect(screen.getByRole("dialog")).toHaveAccessibleName("Cancelar a varredura?");
  fireEvent.click(screen.getByRole("button", { name: "Voltar" }));

  await waitFor(() => expect(trigger).toHaveFocus());
});
