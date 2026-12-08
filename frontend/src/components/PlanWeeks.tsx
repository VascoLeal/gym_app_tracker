import { useState } from "react";
import { ApiError } from "../api/client";
import {
  addPrescription,
  resetPrescription,
  saveSets,
  type ExercisePrescription,
  type Mesocycle,
  type TemplateExercise,
  type Week,
} from "../api/mesocycles";
import { PLAN_SOURCE_LABELS } from "../constants";
import { isRestWeek, weekRange, weekTitle } from "../format";
import { ConfirmButton } from "./ConfirmButton";
import { draftFrom, newDraftSet, readDraftSets, type DraftSet } from "./draftSets";
import { PlannedSets } from "./PlannedSets";
import { SetsEditor } from "./SetsEditor";
import { planFor } from "./useWeekPlans";
import { Why } from "./Why";

// The week whose plan is open for editing. Only one at a time on a screen,
// so opening another can't lose unsaved changes.
export interface EditingWeek {
  slotId: number;
  weekId: number;
}

// What every week of a plan needs to know, shared by the draft's
// Prescriptions tab and the mesocycle viewer.
export interface PlanContext {
  mesocycle: Mesocycle;
  byWeek: Record<number, ExercisePrescription[]>;
  token: string;
  // False for a finished mesocycle: its plan is history.
  canChange: boolean;
  editing: EditingWeek | null;
  onEditingChange: (editing: EditingWeek | null) => void;
  // After a save or Reset to auto in week n: fetch the weeks it changed.
  onChanged: (fromWeekNumber: number) => Promise<void>;
  currentWeekId?: number;
}

function sortedSets(plan: ExercisePrescription) {
  return plan.sets.slice().sort((a, b) => a.set_number - b.set_number);
}

function errorMessage(err: unknown): string {
  return err instanceof ApiError ? err.message : "Something went wrong.";
}

// One exercise's plan for some weeks: each week's sets, who owns them and
// why, and what can be done with them.
export function PlanWeeks({
  slot,
  weeks,
  context,
}: {
  slot: TemplateExercise;
  weeks: Week[];
  context: PlanContext;
}) {
  return (
    <ul className="plan-weeks">
      {weeks.map((week) => (
        <WeekRow key={week.id} slot={slot} week={week} context={context} />
      ))}
    </ul>
  );
}

function WeekRow({
  slot,
  week,
  context,
}: {
  slot: TemplateExercise;
  week: Week;
  context: PlanContext;
}) {
  const { mesocycle, token, editing, onEditingChange, onChanged } = context;
  const plan = planFor(context.byWeek, week.id, slot.id);
  const [drafts, setDrafts] = useState<DraftSet[]>([]);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const n = week.week_number;
  const isEditing = editing?.slotId === slot.id && editing.weekId === week.id;
  const isEnginesWeek = plan !== undefined && plan.source !== "athlete";
  const hasLaterWeeks = n < mesocycle.number_of_weeks;
  // A trained week is history. Nothing else is offered while a week is open
  // for editing.
  const canAct = context.canChange && !plan?.trained && editing === null;

  function open() {
    setDrafts(plan && plan.sets.length > 0 ? sortedSets(plan).map(draftFrom) : [newDraftSet()]);
    setError(null);
    onEditingChange({ slotId: slot.id, weekId: week.id });
  }

  async function save() {
    const read = readDraftSets(drafts);
    if ("problem" in read) {
      setError(read.problem);
      return;
    }
    setError(null);
    setIsSaving(true);
    try {
      if (plan) await saveSets(plan.id, read.sets, token);
      else await addPrescription(slot.id, { week_id: week.id, sets: read.sets }, token);
      await onChanged(n);
      onEditingChange(null);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setIsSaving(false);
    }
  }

  async function reset() {
    if (!plan) return;
    setError(null);
    try {
      await resetPrescription(plan.id, token);
      await onChanged(n);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  // What a week with no sets says instead.
  function emptyText(): string {
    if (isRestWeek(week, mesocycle)) return "Rest week: no workouts.";
    if (n === 1 || !context.canChange) return "Not planned yet";
    return "The engine fills this in once week 1 is planned.";
  }

  function editorHint(): string {
    if (n === 1) {
      // A 1-week block has nothing after week 1 for the engine to build.
      return hasLaterWeeks
        ? `The engine builds ${weekRange(2, mesocycle.number_of_weeks)} from week 1.`
        : "";
    }
    const later = hasLaterWeeks ? " and builds the weeks after it from your plan" : "";
    if (isEnginesWeek) {
      return `Saving makes week ${n} yours: the engine stops changing it${later}. Reset to auto hands it back.`;
    }
    return hasLaterWeeks ? "The engine builds the weeks after this one from it." : "";
  }

  const badge = plan?.trained
    ? { kind: "done", label: "Done" }
    : plan
      ? { kind: plan.source, label: PLAN_SOURCE_LABELS[plan.source] ?? plan.source }
      : null;
  const hint = isEditing ? editorHint() : "";

  return (
    <li className={week.id === context.currentWeekId ? "plan-week viewer-week-current" : "plan-week"}>
      <div className="plan-week-header">
        <span className="plan-week-title">{weekTitle(week, mesocycle)}</span>
        {badge && <span className={`plan-badge plan-badge-${badge.kind}`}>{badge.label}</span>}
      </div>

      {isEditing ? (
        <div className="plan-editor">
          {hint && <p className="plan-hint">{hint}</p>}
          <SetsEditor sets={drafts} onChange={setDrafts} />
          {error && <p className="auth-error">{error}</p>}
          <div className="plan-editor-actions">
            <button type="button" onClick={save} disabled={isSaving}>
              {isSaving ? "Saving…" : "Save"}
            </button>
            <button
              type="button"
              className="link-button"
              onClick={() => onEditingChange(null)}
              disabled={isSaving}
            >
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <>
          {plan && plan.sets.length > 0 ? (
            <PlannedSets className="plan-week-sets" sets={sortedSets(plan)} />
          ) : (
            <span className="plan-week-sets">{emptyText()}</span>
          )}
          {plan?.reason && <Why label="Why?" text={plan.reason} />}
          {canAct && (plan || n === 1) && (
            <div className="plan-week-actions">
              {plan ? (
                <button type="button" className="small-button" onClick={open}>
                  {isEnginesWeek ? "Change" : "Edit"}
                </button>
              ) : (
                <button type="button" onClick={open}>
                  Plan week 1
                </button>
              )}
              {plan && n > 1 && plan.source === "athlete" && (
                <ConfirmButton
                  label="Reset to auto"
                  tone="plain"
                  message={`Hand week ${n} back to the engine? Your plan for it is replaced by the engine's${hasLaterWeeks ? ", and the weeks after it are rebuilt from that" : ""}.`}
                  confirmLabel="Reset to auto"
                  cancelLabel="Keep mine"
                  onConfirm={reset}
                />
              )}
            </div>
          )}
          {error && <p className="auth-error">{error}</p>}
        </>
      )}
    </li>
  );
}
