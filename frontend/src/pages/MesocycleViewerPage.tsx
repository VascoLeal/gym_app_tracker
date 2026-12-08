import { useEffect, useState } from "react";
import { useAuth } from "../auth/AuthContext";
import { ApiError } from "../api/client";
import {
  deleteMesocycle,
  editMesocycle,
  getMesocycle,
  listMesocycleSessions,
  stopMesocycle,
  type Mesocycle,
  type SessionSummary,
  type TemplateExercise,
} from "../api/mesocycles";
import {
  correctLoggedSet,
  getSession,
  logSet,
  removeLoggedSet,
  type PerformedExercise,
  type PrescribedSet,
  type SetPerformance,
  type WorkoutSession,
} from "../api/sessions";
import { ConfirmButton } from "../components/ConfirmButton";
import { MesocycleDetailsForm } from "../components/MesocycleDetailsForm";
import { PlannedSets } from "../components/PlannedSets";
import { PlanWeeks, type EditingWeek, type PlanContext } from "../components/PlanWeeks";
import { SetForm, type LoggedValues } from "../components/SetForm";
import { planFor, useWeekPlans } from "../components/useWeekPlans";
import {
  describePerformed,
  describeTarget,
  finalWeekLabel,
  positionLabel,
  statusLabel,
  weeksLabel,
} from "../format";

const SESSION_STATUS_LABELS: Record<SessionSummary["status"], string> = {
  completed: "Done",
  in_progress: "In progress",
  abandoned: "Abandoned",
};

function errorMessage(err: unknown): string {
  return err instanceof ApiError ? err.message : "Something went wrong.";
}

// One exercise's plan, week by week. Closed, an active mesocycle shows the
// current week only, so a 12-week block stays short on a phone. A finished
// one has no current week, so it shows just the name until opened. Open, an
// active mesocycle's weeks that aren't trained yet can be changed (D-2).
function ExercisePlan({ slot, context }: { slot: TemplateExercise; context: PlanContext }) {
  const [isOpen, setIsOpen] = useState(false);
  const { mesocycle, byWeek } = context;
  const weeks = mesocycle.weeks.slice().sort((a, b) => a.week_number - b.week_number);
  const currentWeek = weeks.find((w) => w.id === context.currentWeekId) ?? null;
  // Closing would drop an editor open in here, with its unsaved changes.
  const isEditingHere = context.editing?.slotId === slot.id;

  // The current week's sets, under the exercise's name while it's closed.
  function currentPlan(week: { id: number; week_number: number }) {
    const plan = planFor(byWeek, week.id, slot.id);
    const heading = `Week ${week.week_number}:`;
    if (!plan || plan.sets.length === 0) {
      return <span className="set-target">{heading} Not planned yet</span>;
    }
    const sets = plan.sets.slice().sort((a, b) => a.set_number - b.set_number);
    return <PlannedSets className="set-target" heading={heading} sets={sets} />;
  }

  return (
    <div className="viewer-exercise">
      <button
        type="button"
        className="disclosure"
        aria-expanded={isOpen}
        disabled={isEditingHere}
        onClick={() => setIsOpen(!isOpen)}
      >
        <span className="set-label">{slot.exercise_name}</span>
        {!isOpen && currentWeek && currentPlan(currentWeek)}
      </button>
      {isOpen && <PlanWeeks slot={slot} weeks={weeks} context={context} />}
    </div>
  );
}

// What a workout's sets need to know about the rest of the viewer.
interface SessionContext {
  // True for a completed workout of the active mesocycle (A3).
  canCorrect: boolean;
  // The set open for changing, as "sessionId:row", if any. One thing is open
  // in the viewer at a time, a set or a week's plan, so opening another can't
  // lose unsaved changes.
  correcting: string | null;
  onCorrectingChange: (correcting: string | null) => void;
}

// One set of a workout, as planned and as logged. In a completed workout of
// the active mesocycle it can be changed, or logged if it was forgotten.
function SessionSet({
  label,
  prescribed,
  performed,
  rowKey,
  context,
  onSubmit,
  onRemove,
}: {
  label: string;
  prescribed: PrescribedSet | null;
  performed: SetPerformance | undefined;
  rowKey: string;
  context: SessionContext;
  onSubmit: (values: LoggedValues) => Promise<void>;
  onRemove?: () => Promise<void>;
}) {
  const { canCorrect, correcting, onCorrectingChange } = context;

  if (correcting === rowKey) {
    return (
      <li className="viewer-set-open">
        <SetForm
          heading={<span className="viewer-week-label">{label}</span>}
          prescribed={prescribed}
          logged={performed}
          onSubmit={onSubmit}
          onCancel={() => onCorrectingChange(null)}
          onRemove={onRemove}
        >
          <p className="plan-hint">The engine rebuilds the weeks after this workout from your change.</p>
        </SetForm>
      </li>
    );
  }

  return (
    <li>
      <span className="viewer-week-label">{label}</span>
      <span className="viewer-set-result">
        <span className="viewer-set-text">
          <span>{performed ? `Done: ${describePerformed(performed)}` : "Not logged"}</span>
          {performed?.notes && <span className="set-note">{performed.notes}</span>}
        </span>
        {canCorrect && correcting === null && (
          <button type="button" className="small-button" onClick={() => onCorrectingChange(rowKey)}>
            {performed ? "Change" : "Log"}
          </button>
        )}
      </span>
    </li>
  );
}

// One past or current workout. Opening it loads what was planned and what
// was logged, set by set.
function SessionRow({
  summary,
  token,
  context,
  onChanged,
}: {
  summary: SessionSummary;
  token: string;
  context: SessionContext;
  // After a change to this workout, reloads what it changed elsewhere.
  onChanged: (weekNumber: number) => Promise<void>;
}) {
  const [isOpen, setIsOpen] = useState(false);
  const [detail, setDetail] = useState<WorkoutSession | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Closing would drop a set open in here, with its unsaved changes.
  const isCorrectingHere = context.correcting?.startsWith(`${summary.id}:`) ?? false;

  function toggle() {
    const opening = !isOpen;
    setIsOpen(opening);
    if (opening && detail === null) {
      getSession(summary.id, token)
        .then(setDetail)
        .catch((err) => setError(errorMessage(err)));
    }
  }

  // A refusal stays in the open form. Once a change is saved, this workout,
  // its set count and the engine's weeks reload before the form closes, so
  // the old numbers don't flash back.
  async function save(write: Promise<unknown>) {
    await write;
    try {
      const [fresh] = await Promise.all([
        getSession(summary.id, token),
        onChanged(summary.week_number),
      ]);
      setDetail(fresh);
      setError(null);
    } catch (err) {
      setError(errorMessage(err));
    }
    context.onCorrectingChange(null);
  }

  function bodyFor(values: LoggedValues) {
    return {
      actual_weight: values.weight,
      actual_reps: values.reps,
      actual_rpe: values.rpe,
      notes: values.notes || null,
    };
  }

  function setRow(
    exercise: PerformedExercise,
    prescribed: PrescribedSet | null,
    performed: SetPerformance | undefined,
    label: string
  ) {
    const row = performed ? `logged-${performed.id}` : `planned-${prescribed?.id}`;
    return (
      <SessionSet
        key={row}
        label={label}
        prescribed={prescribed}
        performed={performed}
        rowKey={`${summary.id}:${row}`}
        context={context}
        onSubmit={(values) =>
          save(
            performed
              ? correctLoggedSet(performed.id, bodyFor(values), token)
              : logSet(
                  exercise.id,
                  { set_prescription_id: prescribed?.id ?? null, ...bodyFor(values) },
                  token
                )
          )
        }
        onRemove={performed ? () => save(removeLoggedSet(performed.id, token)) : undefined}
      />
    );
  }

  return (
    <div className="viewer-session">
      <button
        type="button"
        className="disclosure"
        aria-expanded={isOpen}
        disabled={isCorrectingHere}
        onClick={toggle}
      >
        <span className="set-label">
          {positionLabel(summary.week_number, summary.day_number, summary.training_days_per_week)}{" "}
          · {summary.workout_template_name}
        </span>
        <span className="set-target">
          {SESSION_STATUS_LABELS[summary.status]} · {summary.sets_logged} set
          {summary.sets_logged === 1 ? "" : "s"} logged
        </span>
      </button>
      {isOpen && error && <p className="auth-error">{error}</p>}
      {isOpen && !error && detail === null && <p className="set-target">Loading…</p>}
      {isOpen &&
        detail?.performed_exercises
          .slice()
          .sort((a, b) => a.order_performed - b.order_performed)
          .map((exercise) => {
            const loggedById = new Map(
              exercise.performed_sets
                .filter((s) => s.set_prescription_id != null)
                .map((s) => [s.set_prescription_id, s])
            );
            const extras = exercise.performed_sets.filter((s) => s.set_prescription_id == null);
            return (
              <div key={exercise.id} className="viewer-session-exercise">
                <h4>{exercise.exercise_name}</h4>
                <ul className="viewer-weeks">
                  {exercise.prescribed_sets
                    .slice()
                    .sort((a, b) => a.set_number - b.set_number)
                    .map((prescribed) =>
                      setRow(
                        exercise,
                        prescribed,
                        loggedById.get(prescribed.id),
                        `Set ${prescribed.set_number} · target ${describeTarget(prescribed)}`
                      )
                    )}
                  {extras.map((performed, i) =>
                    setRow(exercise, null, performed, `Extra set ${i + 1}`)
                  )}
                </ul>
              </div>
            );
          })}
    </div>
  );
}

// A mesocycle at a glance: where you are, the plan for every week, and every
// workout so far. Home opens it for the active mesocycle, whose coming weeks
// can be changed here, and for finished ones in History (completed or
// stopped), which are read-only.
export function MesocycleViewerPage({
  mesocycleId,
  onDone,
}: {
  mesocycleId: number;
  onDone: () => void;
}) {
  const { token } = useAuth();
  const [mesocycle, setMesocycle] = useState<Mesocycle | null>(null);
  const [sessions, setSessions] = useState<SessionSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<EditingWeek | null>(null);
  const [correcting, setCorrecting] = useState<string | null>(null);
  const [isRenaming, setIsRenaming] = useState(false);
  const plans = useWeekPlans(mesocycle, token);

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    Promise.all([getMesocycle(mesocycleId, token), listMesocycleSessions(mesocycleId, token)])
      .then(([loaded, history]) => {
        if (cancelled) return;
        setMesocycle(loaded);
        setSessions(history);
      })
      .catch((err) => {
        if (!cancelled) setError(errorMessage(err));
      });
    return () => {
      cancelled = true;
    };
  }, [mesocycleId, token]);

  const byWeek = plans.byWeek;
  if (!token || mesocycle === null || byWeek === null || sessions === null) {
    const loadError = error ?? plans.error;
    return (
      <div className="builder-screen">
        {loadError ? <p className="auth-error">{loadError}</p> : <p>Loading…</p>}
        <button type="button" className="link-button back-link" onClick={onDone}>
          ← Home
        </button>
      </div>
    );
  }

  async function handleEnd(keepAsHistory: boolean) {
    setError(null);
    try {
      await stopMesocycle(mesocycleId, keepAsHistory, token!);
      onDone();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function handleDelete() {
    setError(null);
    try {
      await deleteMesocycle(mesocycleId, token!);
      onDone();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  // After a change to a completed workout of week n: its set count, and the
  // weeks after it, which the engine has just rebuilt.
  async function handleWorkoutChanged(weekNumber: number) {
    const [history] = await Promise.all([
      listMesocycleSessions(mesocycleId, token!),
      plans.reloadFrom(weekNumber + 1),
    ]);
    setSessions(history);
  }

  const isActive = mesocycle.status === "active";
  const openWorkoutNote = mesocycle.in_progress_session_id
    ? " The workout in progress is closed too."
    : "";
  const currentWeek = isActive
    ? (mesocycle.weeks.find((w) => w.week_number === mesocycle.current_week_number) ??
      mesocycle.weeks[0])
    : undefined;
  // One thing open at a time: a week's plan, a workout's set, or the name.
  const nothingElseOpen = editing === null && correcting === null && !isRenaming;
  const context: PlanContext = {
    mesocycle,
    byWeek,
    token,
    canChange: isActive && correcting === null && !isRenaming,
    editing,
    onEditingChange: setEditing,
    onChanged: plans.reloadFrom,
    currentWeekId: currentWeek?.id,
  };

  return (
    <div className="builder-screen">
      <button type="button" className="link-button back-link" onClick={onDone}>
        ← Home
      </button>
      {isRenaming ? (
        // Only the name: a running mesocycle's shape is fixed (B1).
        <MesocycleDetailsForm
          initial={{
            name: mesocycle.name,
            number_of_weeks: mesocycle.number_of_weeks,
            final_week_strategy: mesocycle.final_week_strategy,
          }}
          nameOnly
          saveLabel="Save name"
          savingLabel="Saving…"
          onSave={async ({ name }) => {
            setMesocycle(await editMesocycle(mesocycleId, { name }, token));
            setIsRenaming(false);
          }}
          onCancel={() => setIsRenaming(false)}
        />
      ) : (
        <h1>{mesocycle.name}</h1>
      )}
      {isActive && mesocycle.current_day_number !== null && (
        <p className="position-label">
          {positionLabel(
            mesocycle.current_week_number,
            mesocycle.current_day_number,
            mesocycle.training_days_per_week
          )}
        </p>
      )}
      <p className="card-meta">
        {weeksLabel(mesocycle.number_of_weeks)} · Final week:{" "}
        {finalWeekLabel(mesocycle.final_week_strategy)} · {statusLabel(mesocycle.status)}
      </p>
      {isActive && !isRenaming && (
        <button
          type="button"
          className="small-button details-button"
          disabled={!nothingElseOpen}
          onClick={() => setIsRenaming(true)}
        >
          Rename
        </button>
      )}
      {error && <p className="auth-error">{error}</p>}

      <h2 className="section-heading">Plan</h2>
      {mesocycle.workout_templates.map((template, index) => (
        <div key={template.id} className="template-card">
          <h3>
            Day {index + 1} · {template.name}
          </h3>
          {template.exercises.map((slot) => (
            <ExercisePlan key={slot.id} slot={slot} context={context} />
          ))}
        </div>
      ))}

      <h2 className="section-heading">Workouts</h2>
      {sessions.length === 0 ? (
        <p className="exercise-picker-meta">No workouts yet.</p>
      ) : (
        <div className="template-card">
          {sessions
            .slice()
            .reverse()
            .map((summary) => (
              <SessionRow
                key={summary.id}
                summary={summary}
                token={token}
                context={{
                  // A workout in progress is changed on the workout page.
                  canCorrect:
                    isActive && summary.status === "completed" && editing === null && !isRenaming,
                  correcting,
                  onCorrectingChange: setCorrecting,
                }}
                onChanged={handleWorkoutChanged}
              />
            ))}
        </div>
      )}

      {isActive ? (
        <div className="danger-zone">
          <ConfirmButton
            label="Stop mesocycle"
            message={`Stop "${mesocycle.name}" now? It's kept in your history as stopped, and no more workouts can be logged in it.${openWorkoutNote}`}
            confirmLabel="Stop mesocycle"
            cancelLabel="Keep training"
            onConfirm={() => handleEnd(true)}
          />
          <ConfirmButton
            label="Delete mesocycle"
            message={`Delete "${mesocycle.name}" permanently? Its plan and every workout logged in it are erased. This can't be undone.`}
            confirmLabel="Delete permanently"
            onConfirm={() => handleEnd(false)}
          />
        </div>
      ) : (
        mesocycle.status !== "draft" && (
          <div className="danger-zone">
            <ConfirmButton
              label="Delete mesocycle"
              message={`Delete "${mesocycle.name}" permanently? Its plan and every workout logged in it are erased. This can't be undone.`}
              confirmLabel="Delete permanently"
              onConfirm={handleDelete}
            />
          </div>
        )
      )}
    </div>
  );
}
