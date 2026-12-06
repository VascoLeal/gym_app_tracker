import { useState } from "react";

// A button that asks first. Tapping it opens a short panel stating the
// consequence in plain words, with the real action and a way out; nothing
// happens until the second tap. Built in the page rather than with
// window.confirm so it matches the dark UI and keeps large touch targets.
export function ConfirmButton({
  label,
  message,
  confirmLabel,
  cancelLabel = "Cancel",
  onConfirm,
}: {
  label: string;
  message: string;
  confirmLabel: string;
  cancelLabel?: string;
  onConfirm: () => Promise<void>;
}) {
  const [isAsking, setIsAsking] = useState(false);
  const [isWorking, setIsWorking] = useState(false);

  if (!isAsking) {
    return (
      <button type="button" className="danger-link" onClick={() => setIsAsking(true)}>
        {label}
      </button>
    );
  }

  async function handleConfirm() {
    setIsWorking(true);
    try {
      await onConfirm();
    } finally {
      setIsWorking(false);
      setIsAsking(false);
    }
  }

  return (
    <div className="confirm-panel" role="alertdialog" aria-label={label}>
      <p>{message}</p>
      <button type="button" className="danger-button" disabled={isWorking} onClick={handleConfirm}>
        {isWorking ? "Working…" : confirmLabel}
      </button>
      <button
        type="button"
        className="link-button"
        disabled={isWorking}
        onClick={() => setIsAsking(false)}
      >
        {cancelLabel}
      </button>
    </div>
  );
}
