import { useState } from "react";
import type { Mesocycle, TemplateExercise, Week } from "../api/mesocycles";
import { PlanWeeks, type EditingWeek, type PlanContext } from "../components/PlanWeeks";
import { planFor, useWeekPlans } from "../components/useWeekPlans";
import { weekRange } from "../format";

// The weeks after week 1, behind a tap so a long block stays short on a
// phone. They're the engine's preview until a workout adjusts them.
function LaterWeeks({
  slot,
  weeks,
  context,
}: {
  slot: TemplateExercise;
  weeks: Week[];
  context: PlanContext;
}) {
  const [isOpen, setIsOpen] = useState(false);
  const first = weeks[0].week_number;
  const last = weeks[weeks.length - 1].week_number;
  const range = weekRange(first, last);
  // Closing would drop an editor open in here, with its unsaved changes.
  const isEditingHere =
    context.editing?.slotId === slot.id && weeks.some((w) => w.id === context.editing?.weekId);

  return (
    <div className="later-weeks">
      <button
        type="button"
        className="disclosure"
        aria-expanded={isOpen}
        disabled={isEditingHere}
        onClick={() => setIsOpen(!isOpen)}
      >
        <span className="set-label">
          {isOpen ? "Hide" : "Show"} {range}
        </span>
      </button>
      {isOpen && <PlanWeeks slot={slot} weeks={weeks} context={context} />}
    </div>
  );
}

// A draft's Prescriptions tab (C3). Week 1 is the athlete's input; the
// engine previews every later week from it as soon as it's saved, and any
// of them can still be changed by hand.
export function PrescriptionsSection({
  mesocycle,
  token,
}: {
  mesocycle: Mesocycle;
  token: string;
}) {
  const { byWeek, error, reloadFrom } = useWeekPlans(mesocycle, token);
  const [editing, setEditing] = useState<EditingWeek | null>(null);

  const weeks = mesocycle.weeks.slice().sort((a, b) => a.week_number - b.week_number);
  const [firstWeek, ...laterWeeks] = weeks;

  if (error) return <p className="auth-error">{error}</p>;
  if (byWeek === null) return <p>Loading prescriptions…</p>;

  const context: PlanContext = {
    mesocycle,
    byWeek,
    token,
    canChange: mesocycle.status === "draft" || mesocycle.status === "active",
    editing,
    onEditingChange: setEditing,
    onChanged: reloadFrom,
  };

  const days = mesocycle.workout_templates
    .slice()
    .sort((a, b) => a.order_in_split - b.order_in_split);

  return (
    <div className="prescriptions-section">
      <p className="exercise-picker-meta">
        {laterWeeks.length > 0
          ? "Plan week 1 of each exercise. The engine previews the rest of the mesocycle from it in your gym's weights, then adjusts the plan after each workout."
          : "Plan week 1 of each exercise. It's this mesocycle's only week, so the engine has nothing to preview."}
      </p>
      {days.flatMap((day) =>
        day.exercises
          .slice()
          .sort((a, b) => a.order_in_workout - b.order_in_workout)
          .map((slot) => {
            const hasLaterPlans = laterWeeks.some((w) => planFor(byWeek, w.id, slot.id));
            return (
              <div key={slot.id} className="prescription-slot">
                <h3>
                  {slot.exercise_name}{" "}
                  <span className="exercise-picker-meta">({day.name})</span>
                </h3>
                <PlanWeeks slot={slot} weeks={[firstWeek]} context={context} />
                {laterWeeks.length > 0 &&
                  (planFor(byWeek, firstWeek.id, slot.id) || hasLaterPlans ? (
                    <LaterWeeks slot={slot} weeks={laterWeeks} context={context} />
                  ) : (
                    <p className="exercise-picker-meta">
                      {laterWeeks.length === 1
                        ? "Week 2 is"
                        : `Weeks 2–${mesocycle.number_of_weeks} are`}{" "}
                      filled in once week 1 is planned.
                    </p>
                  ))}
              </div>
            );
          })
      )}
    </div>
  );
}
