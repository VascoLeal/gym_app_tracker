import { useState } from "react";
import { ApiError } from "../api/client";
import { FINAL_WEEK_STRATEGIES, MAX_WEEKS, MIN_WEEKS } from "../constants";
import { finalWeekLabel } from "../format";
import { parseWholeNumber } from "../numbers";

export interface MesocycleDetails {
  name: string;
  number_of_weeks: number;
  final_week_strategy: string;
}

// A mesocycle's name, length and final week: to create a draft, or to change
// a draft's details (B1). With nameOnly it asks for the name alone, for a
// mesocycle that has started and whose shape is fixed. A 1-week mesocycle can
// only end with a normal week, as the server also checks: its only week is
// week 1, so there's no separate last week to deload or test in (B5).
export function MesocycleDetailsForm({
  initial,
  saveLabel,
  savingLabel,
  nameOnly = false,
  waiting = false,
  onSave,
  onCancel,
}: {
  initial: MesocycleDetails;
  saveLabel: string;
  savingLabel: string;
  nameOnly?: boolean;
  // True while the screen asks something first, so the form can't change
  // under the question.
  waiting?: boolean;
  // A refusal it throws is shown in the form, which stays open.
  onSave: (details: MesocycleDetails) => Promise<void>;
  onCancel: () => void;
}) {
  const [name, setName] = useState(initial.name);
  const [weeks, setWeeks] = useState(String(initial.number_of_weeks));
  const [finalWeek, setFinalWeek] = useState(initial.final_week_strategy);
  const [error, setError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  const length = parseWholeNumber(weeks);
  const lengthIsValid = length !== null && length >= MIN_WEEKS && length <= MAX_WEEKS;
  const isOneWeek = length === 1;
  // The choice is kept while the length is 1, so going back to 4 weeks
  // restores it.
  const effectiveFinalWeek = isOneWeek ? "normal" : finalWeek;
  const canSave = name.trim() !== "" && (nameOnly || lengthIsValid) && !isSaving && !waiting;

  async function handleSave() {
    if (!canSave) return;
    setError(null);
    setIsSaving(true);
    try {
      await onSave(
        nameOnly || length === null
          ? { ...initial, name: name.trim() }
          : { name: name.trim(), number_of_weeks: length, final_week_strategy: effectiveFinalWeek }
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong.");
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <fieldset className="details-form" disabled={waiting || isSaving}>
      {error && <p className="auth-error">{error}</p>}
      <label>
        Name
        <input value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      {!nameOnly && (
        <>
          <label>
            Length (weeks, {MIN_WEEKS}–{MAX_WEEKS})
            <input
              type="number"
              inputMode="numeric"
              min={MIN_WEEKS}
              max={MAX_WEEKS}
              value={weeks}
              onChange={(e) => setWeeks(e.target.value)}
            />
          </label>
          {weeks.trim() !== "" && !lengthIsValid && (
            <p className="plan-hint">
              A mesocycle can be {MIN_WEEKS} to {MAX_WEEKS} weeks long.
            </p>
          )}
          <label>
            Final week
            <select
              value={effectiveFinalWeek}
              disabled={isOneWeek}
              onChange={(e) => setFinalWeek(e.target.value)}
            >
              {FINAL_WEEK_STRATEGIES.map((s) => (
                <option key={s} value={s}>
                  {finalWeekLabel(s)}
                </option>
              ))}
            </select>
          </label>
          {isOneWeek && (
            <p className="plan-hint">
              A 1-week mesocycle ends with a normal week: its only week is week 1, which you
              plan yourself.
            </p>
          )}
        </>
      )}
      <button type="button" disabled={!canSave} onClick={handleSave}>
        {isSaving ? savingLabel : saveLabel}
      </button>
      <button type="button" className="link-button" onClick={onCancel}>
        Cancel
      </button>
    </fieldset>
  );
}
