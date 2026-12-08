import { useState } from "react";
import { ApiError } from "../api/client";
import { editMesocycle, listWeekPrescriptions, type Mesocycle } from "../api/mesocycles";
import { MesocycleDetailsForm, type MesocycleDetails } from "./MesocycleDetailsForm";

// "A", "A and B", "A, B and C".
function listOf(names: string[]): string {
  if (names.length <= 1) return names.join("");
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

// The exercises with a plan the athlete made themselves in the weeks a
// shorter length removes. The engine's weeks go without asking: it would
// rebuild them anyway.
async function ownPlansPast(mesocycle: Mesocycle, newLength: number, token: string) {
  const removed = mesocycle.weeks.filter((w) => w.week_number > newLength);
  const plans = (await Promise.all(removed.map((w) => listWeekPrescriptions(w.id, token)))).flat();
  const names = new Map(
    mesocycle.workout_templates.flatMap((t) =>
      t.exercises.map((e) => [e.id, e.exercise_name] as const)
    )
  );
  const own = plans
    .filter((p) => p.source === "athlete" && p.sets.length > 0)
    .map((p) => names.get(p.template_exercise_id) ?? "an exercise");
  return [...new Set(own)];
}

function shorteningMessage(oldLength: number, newLength: number, exercises: string[]): string {
  const first = newLength + 1;
  const weeks = first === oldLength ? `Week ${oldLength} has` : `Weeks ${first}–${oldLength} have`;
  return `${weeks} plans you made yourself, for ${listOf(exercises)}. Shortening to ${newLength} week${newLength === 1 ? "" : "s"} removes them, and this can't be undone.`;
}

// Changes a draft's name, length and final week (B1). Shortening removes the
// weeks past the new end with their plans, so it asks first when any of those
// plans is the athlete's own.
export function EditDraftDetails({
  mesocycle,
  token,
  onSaved,
  onCancel,
}: {
  mesocycle: Mesocycle;
  token: string;
  onSaved: (updated: Mesocycle) => void;
  onCancel: () => void;
}) {
  const [asking, setAsking] = useState<{ details: MesocycleDetails; message: string } | null>(
    null
  );
  const [error, setError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  async function save(details: MesocycleDetails) {
    onSaved(await editMesocycle(mesocycle.id, details, token));
  }

  async function handleSave(details: MesocycleDetails) {
    if (details.number_of_weeks < mesocycle.number_of_weeks) {
      const own = await ownPlansPast(mesocycle, details.number_of_weeks, token);
      if (own.length > 0) {
        setAsking({
          details,
          message: shorteningMessage(mesocycle.number_of_weeks, details.number_of_weeks, own),
        });
        return;
      }
    }
    await save(details);
  }

  async function confirmShortening() {
    if (!asking) return;
    setError(null);
    setIsSaving(true);
    try {
      await save(asking.details);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong.");
      setIsSaving(false);
    }
  }

  const newLength = asking?.details.number_of_weeks;
  return (
    <>
      <MesocycleDetailsForm
        initial={{
          name: mesocycle.name,
          number_of_weeks: mesocycle.number_of_weeks,
          final_week_strategy: mesocycle.final_week_strategy,
        }}
        saveLabel="Save details"
        savingLabel="Saving…"
        waiting={asking !== null}
        onSave={handleSave}
        onCancel={onCancel}
      />
      {asking && (
        <div className="confirm-panel" role="alertdialog" aria-label="Shorten the mesocycle">
          <p>{asking.message}</p>
          {error && <p className="auth-error">{error}</p>}
          <button
            type="button"
            className="danger-button"
            disabled={isSaving}
            onClick={confirmShortening}
          >
            {isSaving ? "Saving…" : `Shorten to ${newLength} week${newLength === 1 ? "" : "s"}`}
          </button>
          <button
            type="button"
            className="link-button"
            disabled={isSaving}
            onClick={() => {
              setAsking(null);
              setError(null);
            }}
          >
            Go back
          </button>
        </div>
      )}
    </>
  );
}
