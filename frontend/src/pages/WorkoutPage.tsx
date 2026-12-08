import { useEffect, useState } from "react";
import { useAuth } from "../auth/AuthContext";
import { ApiError } from "../api/client";
import {
  abandonSession,
  completeSession,
  correctLoggedSet,
  getSession,
  logSet,
  removeLoggedSet,
  type PerformedExercise,
  type PrescribedSet,
  type SetPerformance,
  type WorkoutSession,
} from "../api/sessions";
import { SetForm, type LoggedValues } from "../components/SetForm";
import { Why } from "../components/Why";
import { SET_TYPE_LABELS } from "../constants";
import { describePerformed, describeTarget, positionLabel } from "../format";

function SetHeading({
  prescribed,
  label,
  action,
}: {
  prescribed: PrescribedSet | null;
  label: string;
  // What tapping the row does, shown at its end.
  action?: string;
}) {
  return (
    <span className="set-heading">
      <span className="set-label">{label}</span>
      {prescribed && (
        <>
          <span className="set-badge">
            {SET_TYPE_LABELS[prescribed.set_type] ?? prescribed.set_type}
          </span>
          <span className="set-tempo">{prescribed.tempo} tempo</span>
        </>
      )}
      {action && <span className="set-row-action">{action}</span>}
    </span>
  );
}

// Why this week's targets are what they are (E1): the engine's reason for
// its weeks, or a note that the athlete set them. Nothing when there's no plan.
function targetsExplanation(exercise: PerformedExercise): string | null {
  if (exercise.plan_source === "athlete") {
    return "You set these targets yourself, so the engine leaves them as they are.";
  }
  return exercise.plan_reason;
}

// Exercises whose planned sets are all logged. The page opens with these
// collapsed (A2), so what's left to do is what shows.
function fullyLogged(session: WorkoutSession): Set<number> {
  const done = new Set<number>();
  for (const exercise of session.performed_exercises) {
    const logged = new Set(exercise.performed_sets.map((s) => s.set_prescription_id));
    const planned = exercise.prescribed_sets;
    if (planned.length > 0 && planned.every((p) => logged.has(p.id))) done.add(exercise.id);
  }
  return done;
}

function ExerciseCard({
  exercise,
  token,
  isCollapsed,
  onToggle,
  onChanged,
}: {
  exercise: PerformedExercise;
  token: string;
  isCollapsed: boolean;
  onToggle: () => void;
  onChanged: () => void;
}) {
  // The set the athlete tapped, if any. Otherwise the first set not yet logged.
  const [chosenId, setChosenId] = useState<number | null>(null);
  // The logged set being corrected (A3). While there is one, it's the only
  // set open, so one form is on screen at a time.
  const [correctingId, setCorrectingId] = useState<number | null>(null);

  const prescribedSets = exercise.prescribed_sets
    .slice()
    .sort((a, b) => a.set_number - b.set_number);
  // Pair each logged set with its own prescription by id, never by position.
  const loggedById = new Map<number, SetPerformance>();
  for (const performed of exercise.performed_sets) {
    if (performed.set_prescription_id != null) {
      loggedById.set(performed.set_prescription_id, performed);
    }
  }
  const extraSets = exercise.performed_sets.filter((s) => s.set_prescription_id == null);
  const isCorrecting = exercise.performed_sets.some((s) => s.id === correctingId);
  const firstPending = prescribedSets.find((p) => !loggedById.has(p.id));
  const activeId = isCorrecting
    ? null
    : chosenId !== null && !loggedById.has(chosenId)
      ? chosenId
      : (firstPending?.id ?? null);
  const loggedCount = prescribedSets.filter((p) => loggedById.has(p.id)).length;
  const explanation = targetsExplanation(exercise);

  // A 409 means the screen is out of date (already logged, or the workout
  // ended elsewhere) and a 404 that the set is gone, so the screen reloads as
  // well as showing the message.
  async function sync<T>(request: Promise<T>): Promise<T> {
    try {
      return await request;
    } catch (err) {
      if (err instanceof ApiError && (err.status === 409 || err.status === 404)) onChanged();
      throw err;
    }
  }

  async function log(setPrescriptionId: number | null, values: LoggedValues) {
    await sync(
      logSet(
        exercise.id,
        {
          set_prescription_id: setPrescriptionId,
          actual_weight: values.weight,
          actual_reps: values.reps,
          actual_rpe: values.rpe,
          notes: values.notes || null,
        },
        token
      )
    );
    setChosenId(null);
    onChanged();
  }

  async function correct(loggedId: number, values: LoggedValues) {
    await sync(
      correctLoggedSet(
        loggedId,
        {
          actual_weight: values.weight,
          actual_reps: values.reps,
          actual_rpe: values.rpe,
          notes: values.notes || null,
        },
        token
      )
    );
    setCorrectingId(null);
    onChanged();
  }

  async function remove(loggedId: number) {
    await sync(removeLoggedSet(loggedId, token));
    setCorrectingId(null);
    onChanged();
  }

  function openSet(prescriptionId: number) {
    setCorrectingId(null);
    setChosenId(prescriptionId);
  }

  // A logged set, as a row that opens it for correcting, or open for it.
  // Row keys say which table their id comes from, since a logged set's id
  // can equal a planned set's.
  function loggedRow(performed: SetPerformance, prescribed: PrescribedSet | null, label: string) {
    const target = prescribed && (
      <span className="set-target">Target: {describeTarget(prescribed)}</span>
    );
    if (performed.id === correctingId) {
      return (
        <div key={`logged-${performed.id}`} className="set-row set-row-active">
          <SetForm
            heading={<SetHeading prescribed={prescribed} label={label} />}
            prescribed={prescribed}
            logged={performed}
            onSubmit={(values) => correct(performed.id, values)}
            onCancel={() => setCorrectingId(null)}
            onRemove={() => remove(performed.id)}
          >
            {target}
          </SetForm>
        </div>
      );
    }
    return (
      <button
        key={`logged-${performed.id}`}
        type="button"
        className="set-row set-row-button set-row-done"
        onClick={() => setCorrectingId(performed.id)}
      >
        <SetHeading prescribed={prescribed} label={label} action="Change" />
        {target}
        <span className="set-result">Done: {describePerformed(performed)}</span>
        {performed.notes && <span className="set-note">{performed.notes}</span>}
      </button>
    );
  }

  return (
    <div className="exercise-card">
      <h2 className="exercise-card-title">
        <button
          type="button"
          className="exercise-toggle"
          aria-expanded={!isCollapsed}
          onClick={onToggle}
        >
          <span className="exercise-name">{exercise.exercise_name}</span>
          {prescribedSets.length > 0 && (
            <span className="set-progress">
              {loggedCount}/{prescribedSets.length} sets
            </span>
          )}
          <span className="exercise-chevron" aria-hidden="true">
            {isCollapsed ? "▸" : "▾"}
          </span>
        </button>
      </h2>

      {!isCollapsed && (
        <>
          {explanation && <Why label="Why these targets?" text={explanation} />}

          {prescribedSets.map((prescribed) => {
            const performed = loggedById.get(prescribed.id);
            const label = `Set ${prescribed.set_number}`;

            if (performed) return loggedRow(performed, prescribed, label);

            if (prescribed.id === activeId) {
              return (
                <div key={`planned-${prescribed.id}`} className="set-row set-row-active">
                  <SetForm
                    heading={<SetHeading prescribed={prescribed} label={label} />}
                    prescribed={prescribed}
                    onSubmit={(values) => log(prescribed.id, values)}
                  >
                    <span className="set-target">Target: {describeTarget(prescribed)}</span>
                  </SetForm>
                </div>
              );
            }

            return (
              <button
                key={`planned-${prescribed.id}`}
                type="button"
                className="set-row set-row-button"
                onClick={() => openSet(prescribed.id)}
              >
                <SetHeading prescribed={prescribed} label={label} />
                <span className="set-target">Target: {describeTarget(prescribed)}</span>
              </button>
            );
          })}

          {extraSets.map((performed, i) => loggedRow(performed, null, `Extra set ${i + 1}`))}

          {prescribedSets.length === 0 && !isCorrecting && (
            <div className="set-row set-row-active">
              <SetForm
                key={`extra-${extraSets.length}`}
                heading={<SetHeading prescribed={null} label={`Set ${extraSets.length + 1}`} />}
                prescribed={null}
                onSubmit={(values) => log(null, values)}
              >
                <span className="set-target">No sets planned for this exercise this week.</span>
              </SetForm>
            </div>
          )}
        </>
      )}
    </div>
  );
}

export function WorkoutPage({
  sessionId,
  onExit,
}: {
  sessionId: number;
  onExit: () => void;
}) {
  const { token } = useAuth();
  const [session, setSession] = useState<WorkoutSession | null>(null);
  // Which exercises are collapsed (A2). Set once, when the workout first
  // loads, so logging an exercise's last set doesn't collapse its card under
  // the athlete's thumb.
  const [collapsed, setCollapsed] = useState<Set<number> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isFinishing, setIsFinishing] = useState(false);

  function refresh() {
    if (!token) return;
    getSession(sessionId, token)
      .then((loaded) => {
        setSession(loaded);
        setCollapsed((current) => current ?? fullyLogged(loaded));
      })
      .catch((err) => setError(err instanceof ApiError ? err.message : "Something went wrong."));
  }

  function toggle(exerciseId: number) {
    setCollapsed((current) => {
      const next = new Set(current);
      if (next.has(exerciseId)) next.delete(exerciseId);
      else next.add(exerciseId);
      return next;
    });
  }

  useEffect(refresh, [sessionId, token]);

  async function handleComplete() {
    if (!token) return;
    setIsFinishing(true);
    try {
      await completeSession(sessionId, token);
      onExit();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong.");
    } finally {
      setIsFinishing(false);
    }
  }

  async function handleAbandon() {
    if (!token) return;
    setIsFinishing(true);
    try {
      await abandonSession(sessionId, token);
      onExit();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong.");
    } finally {
      setIsFinishing(false);
    }
  }

  if (!session || !collapsed) {
    return (
      <div className="workout-screen">
        {error ? <p className="auth-error">{error}</p> : <p>Loading…</p>}
      </div>
    );
  }

  const exercises = session.performed_exercises
    .slice()
    .sort((a, b) => a.order_performed - b.order_performed);
  const allCollapsed = exercises.every((e) => collapsed.has(e.id));

  return (
    <div className="workout-screen">
      <h1>{session.workout_template_name}</h1>
      <p className="screen-subtitle">
        {positionLabel(session.week_number, session.day_number, session.training_days_per_week)}
      </p>
      {error && <p className="auth-error">{error}</p>}

      {exercises.length > 1 && (
        <button
          type="button"
          className="small-button collapse-all"
          onClick={() =>
            setCollapsed(allCollapsed ? new Set() : new Set(exercises.map((e) => e.id)))
          }
        >
          {allCollapsed ? "Expand all" : "Collapse all"}
        </button>
      )}

      {exercises.map((exercise) => (
        <ExerciseCard
          key={exercise.id}
          exercise={exercise}
          token={token!}
          isCollapsed={collapsed.has(exercise.id)}
          onToggle={() => toggle(exercise.id)}
          onChanged={refresh}
        />
      ))}

      <div className="workout-actions">
        <button type="button" onClick={handleComplete} disabled={isFinishing}>
          {isFinishing ? "Saving…" : "Complete Workout"}
        </button>
        <button
          type="button"
          className="link-button"
          onClick={handleAbandon}
          disabled={isFinishing}
        >
          Abandon workout
        </button>
      </div>
    </div>
  );
}
