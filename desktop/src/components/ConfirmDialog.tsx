import * as Dialog from "@radix-ui/react-dialog";
import { useRef, type ReactNode, type RefObject } from "react";

interface ConfirmDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  triggerLabel?: string;
  triggerDisabled?: boolean;
  triggerRef?: RefObject<HTMLButtonElement | null>;
  restoreFocusRef?: RefObject<HTMLElement | null>;
  title: string;
  description: string;
  confirmLabel: string;
  busy?: boolean;
  error?: string;
  submitted?: boolean;
  confirmDisabled?: boolean;
  children?: ReactNode;
  onConfirm: () => void;
}

export function ConfirmDialog({
  open,
  onOpenChange,
  triggerLabel,
  triggerDisabled = false,
  triggerRef,
  restoreFocusRef,
  title,
  description,
  confirmLabel,
  busy = false,
  error,
  submitted = false,
  confirmDisabled = false,
  children,
  onConfirm,
}: ConfirmDialogProps) {
  const internalTriggerRef = useRef<HTMLButtonElement>(null);
  const returnFocusRef = restoreFocusRef ?? triggerRef ?? internalTriggerRef;
  const blockDismiss = busy || submitted;

  const setOpen = (nextOpen: boolean) => {
    if (!nextOpen && busy) return;
    onOpenChange(nextOpen);
  };

  return (
    <Dialog.Root open={open} onOpenChange={setOpen}>
      {triggerLabel && (
        <Dialog.Trigger asChild>
          <button
            ref={triggerRef ?? internalTriggerRef}
            type="button"
            disabled={triggerDisabled}
          >
            {triggerLabel}
          </button>
        </Dialog.Trigger>
      )}
      <Dialog.Portal>
        <Dialog.Overlay className="dialog-overlay" />
        <Dialog.Content
          className="confirm-dialog"
          aria-busy={busy}
          onEscapeKeyDown={(event) => {
            if (blockDismiss) event.preventDefault();
          }}
          onInteractOutside={(event) => {
            if (blockDismiss) event.preventDefault();
          }}
          onCloseAutoFocus={(event) => {
            if (!returnFocusRef.current) return;
            event.preventDefault();
            returnFocusRef.current.focus();
          }}
        >
          <Dialog.Title>{title}</Dialog.Title>
          <Dialog.Description>{description}</Dialog.Description>
          {children && <div className="confirm-dialog-body">{children}</div>}
          {error && <p className="dialog-error" role="alert">{error}</p>}
          <div className="confirm-dialog-actions">
            <Dialog.Close asChild>
              <button type="button" disabled={busy}>Voltar</button>
            </Dialog.Close>
            <button
              type="button"
              onClick={onConfirm}
              disabled={busy || submitted || confirmDisabled}
            >
              {busy ? "Confirmando…" : confirmLabel}
            </button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
