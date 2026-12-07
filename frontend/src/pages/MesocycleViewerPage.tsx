import { useEffect, useState } from "react";
import { useAuth } from "../auth/AuthContext";
import { ApiError } from "../api/client";
import {
  deleteMesocycle,
  getMesocycle,
  listMesocycleSessions,
  listWeekPrescriptions,
  stopMesocycle,
  type ExercisePrescription,
  type Mesocycle,
  type SessionSummary,
  type TemplateExercise,
} from "../api/mesocycles";
import { getSession, type WorkoutSession } from "../api/sessions";
import { ConfirmButton } from "../components/ConfirmButton";
import {
  describePerformed,
  describeTarget,
  finalWeekLabel,
  positionLabel,
  statusLabel,
  summarizePlannedSets,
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
// one has no current week, so it shows just the name until opened.
function ExercisePlan({
  slot,
  mesocycle,
  byWeek,
}: {
  slot: TemplateExercise;
  mesocycle: Mesocycle;
  byWeek: Record<number, ExercisePrescription[]>;
}) {
  const [isOpen, setIsOpen] = useState(false);
  const weeks = mesocycle.weeks.slice().sort((a, b) => a.week_number - b.week_number);
  const currentWeek =
    mesocycle.status === "active"
      ? (weeks.find((w) => w.week_number === mesocycle.current_week_number) ?? weeks[0])
      : null;

  function planFor(weekId: number): string {
    const plan = byWeek[weekId]?.find((p) => p.template_exercise_id === slot.id);
    if (!plan || plan.sets.length === 0) return "Not planned yet";
    return summarizePlannedSets(plan.sets.slice().sort((a, b) => a.set_number - b.set_number));
  }

  return (
    <div className="viewer-exercise">
      <button
        type="button"
        className="disclosure"
        aria-expanded={isOpen}
        onClick={() => setIsOpen(!isOpen)}
      >
        <span className="set-label">{slot.exercise_name}</span>
        {!isOpen && currentWeek && (
          <span className="set-target">
            Week {currentWeek.week_number}: {planFor(currentWeek.id)}
          </span>
        )}
      </button>
      {isOpen && (
        <ul className="viewer-weeks">
          {weeks.map((week) => (
            <li
              key={week.id}
              className={week.id === currentWeek?.id ? "viewer-week-current" : undefined}
            >
              <span className="viewer-week-label">
                Week {week.week_number}
                {week.is_deload ? " · deload" : ""}
                {week.target_rpe != null ? ` · RPE ${week.target_rpe}` : ""}
              </span>
              <span>{planFor(week.id)}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// One past or current workout. Opening it loads what was planned and what
// was logged, set by set.
function SessionRow({ summary, token }: { summary: SessionSummary; token: string }) {
  const [isOpen, setIsOpen] = useState(false);
  const [detail, setDetail] = useState<WorkoutSession | null>(null);
  const [error, setError] = useState<string | null>(null);

  function toggle() {
    const opening = !isOpen;
    setIsOpen(opening);
    if (opening && detail === null) {
      getSession(summary.id, token)
        .then(setDetail)
        .catch((err) => setError(errorMessage(err)));
    }
  }

  return (
    <div className="viewer-session">
      <button type="button" className="disclosure" aria-expanded={isOpen} onClick={toggle}>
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
                    .map((prescribed) => {
                      const performed = loggedById.get(prescribed.id);
                      return (
                        <li key={prescribed.id}>
                          <span className="viewer-week-label">
                            Set {prescribed.set_number} · target {describeTarget(prescribed)}
                          </span>
                          <span>{performed ? `Done: ${describePerformed(performed)}` : "Not logged"}</span>
                        </li>
                      );
                    })}
                  {extras.map((performed, i) => (
                    <li key={performed.id}>
                      <span className="viewer-week-label">Extra set {i + 1}</span>
                      <span>Done: {describePerformed(performed)}</span>
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
    </div>
  );
}

// Read-only view of a mesocycle: where you are, the plan for every week,
// and every workout so far. Home opens it for the active mesocycle and for
// finished ones in History (completed or stopped). Editing future weeks from
// here comes with the engine (M4c).
export function MesocycleViewerPage({
  mesocycleId,
  onDone,
}: {
  mesocycleId: number;
  onDone: () => void;
}) {
  const { token } = useAuth();
  const [mesocycle, setMesocycle] = useState<Mesocycle | null>(null);
  const [byWeek, setByWeek] = useState<Record<number, ExercisePrescription[]> | null>(null);
  const [sessions, setSessions] = useState<SessionSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    (async () => {
      try {
        const loaded = await getMesocycle(mesocycleId, token);
        const [plans, history] = await Promise.all([
          Promise.all(loaded.weeks.map((w) => listWeekPrescriptions(w.id, token))),
          listMesocycleSessions(mesocycleId, token),
        ]);
        if (cancelled) return;
        const map: Record<number, ExercisePrescription[]> = {};
        loaded.weeks.forEach((w, i) => {
          map[w.id] = plans[i];
        });
        setMesocycle(loaded);
        setByWeek(map);
        setSessions(history);
      } catch (err) {
        if (!cancelled) setError(errorMessage(err));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [mesocycleId, token]);

  if (!token || mesocycle === null || byWeek === null || sessions === null) {
    return (
      <div className="builder-screen">
        {error ? <p className="auth-error">{error}</p> : <p>Loading…</p>}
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

  const isActive = mesocycle.status === "active";
  const openWorkoutNote = mesocycle.in_progress_session_id
    ? " The workout in progress is closed too."
    : "";

  return (
    <div className="builder-screen">
      <button type="button" className="link-button back-link" onClick={onDone}>
        ← Home
      </button>
      <h1>{mesocycle.name}</h1>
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
        {mesocycle.number_of_weeks} weeks · Final week:{" "}
        {finalWeekLabel(mesocycle.final_week_strategy)} · {statusLabel(mesocycle.status)}
      </p>
      {error && <p className="auth-error">{error}</p>}

      <h2 className="section-heading">Plan</h2>
      {mesocycle.workout_templates.map((template, index) => (
        <div key={template.id} className="template-card">
          <h3>
            Day {index + 1} · {template.name}
          </h3>
          {template.exercises.map((slot) => (
            <ExercisePlan key={slot.id} slot={slot} mesocycle={mesocycle} byWeek={byWeek} />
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
              <SessionRow key={summary.id} summary={summary} token={token} />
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
