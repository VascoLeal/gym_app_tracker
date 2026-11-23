import { useEffect, useState } from "react";
import { useAuth } from "../auth/AuthContext";
import { ApiError } from "../api/client";
import {
  abandonSession,
  completeSession,
  getSession,
  logSet,
  type PerformedExercise,
  type PrescribedSet,
  type SetPerformance,
  type WorkoutSession,
} from "../api/sessions";
import { SET_TYPE_LABELS, WARMUP_SET } from "../constants";

interface LoggedValues {
  weight: number | null;
  reps: number;
  rpe: number | null;
  notes: string;
}

function describeTarget(prescribed: PrescribedSet): string {
  const reps =
    prescribed.rep_range_min === prescribed.rep_range_max
      ? `${prescribed.rep_range_min} reps`
      : `${prescribed.rep_range_min}–${prescribed.rep_range_max} reps`;
  return [
    prescribed.target_weight != null ? `${prescribed.target_weight} kg` : null,
    reps,
    prescribed.target_rpe != null ? `RPE ${prescribed.target_rpe}` : null,
  ]
    .filter(Boolean)
    .join(" · ");
}

function describePerformed(performed: SetPerformance): string {
  const weight = performed.actual_weight != null ? `${performed.actual_weight} kg × ` : "";
  const rpe = performed.actual_rpe != null ? ` @ RPE ${performed.actual_rpe}` : "";
  return `${weight}${performed.actual_reps ?? "–"}${rpe}`;
}

function SetHeading({ prescribed, label }: { prescribed: PrescribedSet | null; label: string }) {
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
    </span>
  );
}

// The input form for one set. Its state belongs to this set alone: the parent
// renders it with a key of the set's prescription id, so React creates a fresh
// form for each set instead of reusing the previous one's typed values (A1).
// Weight starts at the target because it's chosen before lifting. Reps and
// RPE only exist after the set, so the targets are shown as placeholders
// rather than values, and one tap can't log a result nobody performed.
function SetForm({
  prescribed,
  onLog,
}: {
  prescribed: PrescribedSet | null;
  onLog: (values: LoggedValues) => Promise<void>;
}) {
  const asksForRpe = prescribed?.set_type !== WARMUP_SET;
  const [weight, setWeight] = useState(prescribed?.target_weight?.toString() ?? "");
  const [reps, setReps] = useState("");
  const [rpe, setRpe] = useState("");
  const [notes, setNotes] = useState("");
  const [isLogging, setIsLogging] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const canLog = reps !== "" && (!asksForRpe || rpe !== "");

  async function handleLog() {
    setError(null);
    setIsLogging(true);
    try {
      await onLog({
        weight: weight === "" ? null : Number(weight),
        reps: Number(reps),
        rpe: asksForRpe ? Number(rpe) : null,
        notes,
      });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save this set. Try again.");
    } finally {
      setIsLogging(false);
    }
  }

  const repsHint = prescribed
    ? prescribed.rep_range_min === prescribed.rep_range_max
      ? `${prescribed.rep_range_min}`
      : `${prescribed.rep_range_min}–${prescribed.rep_range_max}`
    : "";

  return (
    <>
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
      <input
        type="text"
        aria-label="Note"
        placeholder="Note (optional)"
        value={notes}
        onChange={(e) => setNotes(e.target.value)}
        className="set-note-input"
      />
      {error && <p className="auth-error">{error}</p>}
      <button type="button" disabled={!canLog || isLogging} onClick={handleLog}>
        {isLogging ? "Logging…" : "Log set"}
      </button>
    </>
  );
}

function ExerciseCard({
  exercise,
  token,
  onLogged,
}: {
  exercise: PerformedExercise;
  token: string;
  onLogged: () => void;
}) {
  // The set the athlete tapped, if any. Otherwise the first set not yet logged.
  const [chosenId, setChosenId] = useState<number | null>(null);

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
  const firstPending = prescribedSets.find((p) => !loggedById.has(p.id));
  const activeId =
    chosenId !== null && !loggedById.has(chosenId) ? chosenId : (firstPending?.id ?? null);
  const loggedCount = prescribedSets.filter((p) => loggedById.has(p.id)).length;

  async function log(setPrescriptionId: number | null, values: LoggedValues) {
    try {
      await logSet(
        exercise.id,
        {
          set_prescription_id: setPrescriptionId,
          actual_weight: values.weight,
          actual_reps: values.reps,
          actual_rpe: values.rpe,
          notes: values.notes || null,
        },
        token
      );
      setChosenId(null);
      onLogged();
    } catch (err) {
      // A 409 means the screen is out of date (already logged, or the session
      // ended elsewhere), so reload it as well as showing the message.
      if (err instanceof ApiError && err.status === 409) onLogged();
      throw err;
    }
  }

  return (
    <div className="exercise-card">
      <div className="exercise-card-header">
        <h2>{exercise.exercise_name}</h2>
        {prescribedSets.length > 0 && (
          <span className="set-progress">
            {loggedCount}/{prescribedSets.length} sets
          </span>
        )}
      </div>

      {prescribedSets.map((prescribed) => {
        const performed = loggedById.get(prescribed.id);
        const label = `Set ${prescribed.set_number}`;

        if (performed) {
          return (
            <div key={prescribed.id} className="set-row set-row-done">
              <SetHeading prescribed={prescribed} label={label} />
              <span className="set-target">Target: {describeTarget(prescribed)}</span>
              <span className="set-result">Done: {describePerformed(performed)}</span>
              {performed.notes && <span className="set-note">{performed.notes}</span>}
            </div>
          );
        }

        if (prescribed.id === activeId) {
          return (
            <div key={prescribed.id} className="set-row set-row-active">
              <SetHeading prescribed={prescribed} label={label} />
              <span className="set-target">Target: {describeTarget(prescribed)}</span>
              <SetForm prescribed={prescribed} onLog={(values) => log(prescribed.id, values)} />
            </div>
          );
        }

        return (
          <button
            key={prescribed.id}
            type="button"
            className="set-row set-row-pending"
            onClick={() => setChosenId(prescribed.id)}
          >
            <SetHeading prescribed={prescribed} label={label} />
            <span className="set-target">Target: {describeTarget(prescribed)}</span>
          </button>
        );
      })}

      {extraSets.map((performed, i) => (
        <div key={performed.id} className="set-row set-row-done">
          <SetHeading prescribed={null} label={`Extra set ${i + 1}`} />
          <span className="set-result">Done: {describePerformed(performed)}</span>
          {performed.notes && <span className="set-note">{performed.notes}</span>}
        </div>
      ))}

      {prescribedSets.length === 0 && (
        <div className="set-row set-row-active">
          <SetHeading prescribed={null} label={`Set ${extraSets.length + 1}`} />
          <span className="set-target">No sets planned for this exercise this week.</span>
          <SetForm
            key={`extra-${extraSets.length}`}
            prescribed={null}
            onLog={(values) => log(null, values)}
          />
        </div>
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
  const [error, setError] = useState<string | null>(null);
  const [isFinishing, setIsFinishing] = useState(false);

  function refresh() {
    if (!token) return;
    getSession(sessionId, token)
      .then(setSession)
      .catch((err) => setError(err instanceof ApiError ? err.message : "Something went wrong."));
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

  if (!session) {
    return (
      <div className="workout-screen">
        {error ? <p className="auth-error">{error}</p> : <p>Loading…</p>}
      </div>
    );
  }

  return (
    <div className="workout-screen">
      <h1>Workout</h1>
      {error && <p className="auth-error">{error}</p>}

      {session.performed_exercises
        .slice()
        .sort((a, b) => a.order_performed - b.order_performed)
        .map((exercise) => (
          <ExerciseCard
            key={exercise.id}
            exercise={exercise}
            token={token!}
            onLogged={refresh}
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
