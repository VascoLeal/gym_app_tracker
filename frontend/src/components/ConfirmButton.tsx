import { useState } from "react";

// A button that asks first. Tapping it opens a short panel stating the
// consequence in plain words, with the real action and a way out; nothing
// happens until the second tap. Built in the page rather than with
// window.confirm so it matches the dark UI and keeps large touch targets.
// "danger" is for what can't be undone (deleting); "plain" for what only
// replaces something the athlete can redo, such as Reset to auto.
export function ConfirmButton({
  label,
  message,
  confirmLabel,
  cancelLabel = "Cancel",
  tone = "danger",
  onConfirm,
}: {
  label: string;
  message: string;
  confirmLabel: string;
  cancelLabel?: string;
  tone?: "danger" | "plain";
  onConfirm: () => Promise<void>;
}) {
  const [isAsking, setIsAsking] = useState(false);
  const [isWorking, setIsWorking] = useState(false);
  const isDanger = tone === "danger";

  if (!isAsking) {
    return (
      <button
        type="button"
        className={isDanger ? "danger-link" : "small-button"}
        onClick={() => setIsAsking(true)}
      >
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
    <div
      className={isDanger ? "confirm-panel" : "confirm-panel confirm-panel-plain"}
      role="alertdialog"
      aria-label={label}
    >
      <p>{message}</p>
      <button
        type="button"
        className={isDanger ? "danger-button" : undefined}
        disabled={isWorking}
        onClick={handleConfirm}
      >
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
