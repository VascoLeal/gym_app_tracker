import { useState, type ReactNode } from "react";
import { ApiError } from "../api/client";
import type { PrescribedSet, SetPerformance } from "../api/sessions";
import { WARMUP_SET } from "../constants";
import { repRangeLabel } from "../format";
import { ConfirmButton } from "./ConfirmButton";

export interface LoggedValues {
  weight: number | null;
  reps: number;
  rpe: number | null;
  notes: string;
}

function errorMessage(err: unknown): string {
  return err instanceof ApiError ? err.message : "Couldn't save this set. Try again.";
}

// The form for one set, to log it or, given what was logged, to correct it.
// Its state belongs to this set alone: callers render it with a key per set,
// so React creates a fresh form for each one instead of reusing the previous
// set's typed values (A1, 2026-11-23).
//
// Logging, weight starts at the target because it's chosen before lifting.
// Reps and RPE only exist after the set, so the targets are shown as
// placeholders rather than values, and one tap can't log a result nobody
// performed. Correcting, every box starts at what was logged.
//
// The note sits behind "+ Note", since most sets don't have one (A1,
// 2026-12-08); a set that has a note opens with it showing. "+ Note" is at
// the end of the set's heading line, out of the way of the boxes, so the
// form draws that line itself. While the box is open the same button reads
// "− Note" and closes it again (2026-12-09).
export function SetForm({
  heading,
  children,
  prescribed,
  logged,
  onSubmit,
  onCancel,
  onRemove,
}: {
  heading: ReactNode;
  // Anything between the heading and the boxes, such as the set's target.
  children?: ReactNode;
  prescribed: PrescribedSet | null;
  logged?: SetPerformance;
  onSubmit: (values: LoggedValues) => Promise<void>;
  onCancel?: () => void;
  onRemove?: () => Promise<void>;
}) {
  const asksForRpe = prescribed?.set_type !== WARMUP_SET;
  const [weight, setWeight] = useState(
    (logged ? logged.actual_weight : prescribed?.target_weight)?.toString() ?? ""
  );
  const [reps, setReps] = useState(logged?.actual_reps?.toString() ?? "");
  const [rpe, setRpe] = useState(logged?.actual_rpe?.toString() ?? "");
  const [notes, setNotes] = useState(logged?.notes ?? "");
  const [isNoteOpen, setIsNoteOpen] = useState(notes !== "");
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const canSubmit = reps !== "" && (!asksForRpe || rpe !== "");

  // "− Note" undoes "+ Note": the box closes and what was typed in it goes,
  // so a set never keeps a note nobody can see. Correcting a set that has a
  // note, this removes the note when the correction is saved.
  function closeNote() {
    setNotes("");
    setIsNoteOpen(false);
  }

  async function handleSubmit() {
    setError(null);
    setIsSaving(true);
    try {
      await onSubmit({
        weight: weight === "" ? null : Number(weight),
        reps: Number(reps),
        rpe: asksForRpe ? Number(rpe) : null,
        notes,
      });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setIsSaving(false);
    }
  }

  // ConfirmButton passes errors on, so they're caught here and shown with
  // the form's other messages.
  async function handleRemove() {
    if (!onRemove) return;
    setError(null);
    try {
      await onRemove();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  const repsHint = prescribed
    ? repRangeLabel(prescribed.rep_range_min, prescribed.rep_range_max)
    : "";

  return (
    <div className="set-form">
      <div className="set-form-heading">
        {heading}
        <button
          type="button"
          className="note-toggle"
          aria-expanded={isNoteOpen}
          onClick={isNoteOpen ? closeNote : () => setIsNoteOpen(true)}
        >
          {isNoteOpen ? "− Note" : "+ Note"}
        </button>
      </div>
      {children}
      <div className={asksForRpe ? "set-inputs" : "set-inputs set-inputs-2"}>
        <label>
          kg
          <input
            type="number"
            inputMode="decimal"
            value={weight}
            onChange={(e) => setWeight(e.target.value)}
          />
        </label>
        <label>
          reps
          <input
            type="number"
            inputMode="numeric"
            placeholder={repsHint}
            value={reps}
            onChange={(e) => setReps(e.target.value)}
          />
        </label>
        {asksForRpe && (
          <label>
            RPE
            <input
              type="number"
              inputMode="decimal"
              placeholder={prescribed?.target_rpe?.toString() ?? ""}
              value={rpe}
              onChange={(e) => setRpe(e.target.value)}
            />
          </label>
        )}
      </div>
      {isNoteOpen && (
        <input
          type="text"
          aria-label="Note"
          placeholder="Note"
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          className="set-note-input"
          // Only when tapped open: a set opening with its note shouldn't
          // raise the keyboard.
          autoFocus={notes === ""}
        />
      )}
      {error && <p className="auth-error">{error}</p>}
      <div className="set-form-actions">
        <button type="button" disabled={!canSubmit || isSaving} onClick={handleSubmit}>
          {logged ? (isSaving ? "Saving…" : "Save") : isSaving ? "Logging…" : "Log set"}
        </button>
        {onCancel && (
          <button type="button" className="link-button" disabled={isSaving} onClick={onCancel}>
            Cancel
          </button>
        )}
      </div>
      {onRemove && (
        <ConfirmButton
          label="Remove set"
          message="Remove this logged set? It shows as not logged again, and you can log it again."
          confirmLabel="Remove set"
          cancelLabel="Keep it"
          onConfirm={handleRemove}
        />
      )}
    </div>
  );
}
