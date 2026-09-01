import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { ConfirmDialog } from "./ConfirmDialog";

function ControlledDialog({
  busy = false,
  error,
  submitted = false,
  onConfirm = () => undefined,
}: {
  busy?: boolean;
  error?: string;
  submitted?: boolean;
  onConfirm?: () => void;
}) {
  const [open, setOpen] = useState(false);

  return (
    <>
      <button type="button">Fora do diálogo</button>
      <ConfirmDialog
        open={open}
        onOpenChange={setOpen}
        triggerLabel="Revisar operação"
        title="Confirmar operação"
        description="Confira os arquivos antes de continuar."
        confirmLabel="Continuar"
        busy={busy}
        error={error}
        submitted={submitted}
        onConfirm={onConfirm}
      >
        <p>Resumo selado: hash-1</p>
      </ConfirmDialog>
    </>
  );
}

test("keeps focus trapped and returns it to the trigger when cancelled", async () => {
  render(<ControlledDialog />);

  const outside = screen.getByRole("button", { name: "Fora do diálogo" });
  const trigger = screen.getByRole("button", { name: "Revisar operação" });
  fireEvent.click(trigger);

  const dialog = await screen.findByRole("dialog", { name: "Confirmar operação" });
  expect(dialog).toContainElement(document.activeElement as HTMLElement);

  outside.focus();
  await waitFor(() => expect(dialog).toContainElement(document.activeElement as HTMLElement));

  fireEvent.click(screen.getByRole("button", { name: "Voltar" }));

  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(trigger).toHaveFocus();
});

test("allows Escape before submission and restores focus", async () => {
  render(<ControlledDialog />);

  const trigger = screen.getByRole("button", { name: "Revisar operação" });
  fireEvent.click(trigger);
  fireEvent.keyDown(await screen.findByRole("dialog"), { key: "Escape" });

  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(trigger).toHaveFocus();
});

test("keeps the controlled dialog open while busy and exposes a safe error", async () => {
  const { rerender } = render(<ControlledDialog />);
  fireEvent.click(screen.getByRole("button", { name: "Revisar operação" }));

  rerender(<ControlledDialog busy />);
  const dialog = await screen.findByRole("dialog");
  fireEvent.keyDown(dialog, { key: "Escape" });

  expect(dialog).toBeInTheDocument();
  expect(dialog).toHaveAttribute("aria-busy", "true");
  expect(screen.getByRole("button", { name: "Confirmando…" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Voltar" })).toBeDisabled();

  rerender(<ControlledDialog error="A autorização expirou. Gere um novo resumo." submitted />);

  expect(screen.getByRole("dialog")).toBeInTheDocument();
  expect(screen.getByRole("alert")).toHaveTextContent("A autorização expirou. Gere um novo resumo.");
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
  expect(screen.getByRole("dialog")).toBeInTheDocument();
});

test("does not dismiss a submitted error through outside interaction", async () => {
  const { rerender } = render(<ControlledDialog />);
  const outside = screen.getByRole("button", { name: "Fora do diálogo" });
  fireEvent.click(screen.getByRole("button", { name: "Revisar operação" }));

  rerender(<ControlledDialog error="A autorização expirou. Gere um novo resumo." submitted />);
  const dialog = await screen.findByRole("dialog");
  fireEvent.pointerDown(outside, { button: 0, pointerType: "mouse" });
  fireEvent.click(outside);

  expect(dialog).toBeInTheDocument();
  expect(screen.getByRole("alert")).toHaveTextContent("A autorização expirou. Gere um novo resumo.");
  expect(screen.getByRole("button", { name: "Voltar" })).toBeEnabled();
});
