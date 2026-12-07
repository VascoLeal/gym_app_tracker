import { useEffect, useState } from "react";
import { useAuth } from "../auth/AuthContext";
import { ApiError } from "../api/client";
import { listExercises, type Exercise } from "../api/exercises";
import {
  addTemplateExercise,
  addWorkoutTemplate,
  createMesocycle,
  getMesocycle,
  removeTemplateExercise,
  removeWorkoutTemplate,
  reorderTemplateExercise,
  startMesocycle,
  type Mesocycle,
} from "../api/mesocycles";
import { ExercisePicker } from "../components/ExercisePicker";
import { FINAL_WEEK_STRATEGIES } from "../constants";
import { finalWeekLabel, statusLabel } from "../format";
import { PrescriptionsSection } from "./PrescriptionsSection";

// A plain <select> for adding one more exercise to an already-created
// template — deliberately not the checkbox ExercisePicker used elsewhere,
// since that one's multi-select semantics ("pick every exercise for a brand
// new training day at once") don't fit "add a single exercise to an
// existing day" well.
function AddExerciseDropdown({
  exercises,
  excludeIds,
  onAdd,
}: {
  exercises: Exercise[];
  excludeIds: number[];
  onAdd: (exerciseId: number) => void;
}) {
  const available = exercises.filter((e) => !excludeIds.includes(e.id));
  const [selected, setSelected] = useState<number | "">(available[0]?.id ?? "");

  if (available.length === 0) {
    return <p className="exercise-picker-meta">Every library exercise is already in this day.</p>;
  }

  return (
    <div className="add-exercise-row">
      <select value={selected} onChange={(e) => setSelected(Number(e.target.value))}>
        {available.map((e) => (
          <option key={e.id} value={e.id}>
            {e.name}
          </option>
        ))}
      </select>
      <button type="button" onClick={() => selected !== "" && onAdd(selected)}>
        Add
      </button>
    </div>
  );
}

function TemplatesSection({
  mesocycle,
  exercises,
  token,
  onChanged,
}: {
  mesocycle: Mesocycle;
  exercises: Exercise[];
  token: string;
  onChanged: (updated: Mesocycle) => void;
}) {
  const [error, setError] = useState<string | null>(null);
  const [isAddingTemplate, setIsAddingTemplate] = useState(false);
  const [newTemplateName, setNewTemplateName] = useState("");
  const [newTemplateExerciseIds, setNewTemplateExerciseIds] = useState<number[]>([]);
  const [addingExerciseToTemplateId, setAddingExerciseToTemplateId] = useState<number | null>(
    null
  );

  // Foundational-shape edits (which exercises, which days) are only allowed
  // before the mesocycle starts — per docs/project-brief.md's restriction
  // matrix, since the rotation/RPE-ramp math is built around a fixed shape.
  const isLocked = mesocycle.status !== "draft";

  async function refresh() {
    onChanged(await getMesocycle(mesocycle.id, token));
  }

  async function withErrorHandling(action: () => Promise<void>) {
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong.");
    }
  }

  async function handleAddTemplate() {
    if (!newTemplateName || newTemplateExerciseIds.length === 0) return;
    await withErrorHandling(async () => {
      await addWorkoutTemplate(
        mesocycle.id,
        {
          name: newTemplateName,
          order_in_split: mesocycle.workout_templates.length + 1,
          exercise_ids: newTemplateExerciseIds,
        },
        token
      );
      setNewTemplateName("");
      setNewTemplateExerciseIds([]);
      setIsAddingTemplate(false);
      await refresh();
    });
  }

  return (
    <div className="templates-section">
      {error && <p className="auth-error">{error}</p>}
      {mesocycle.workout_templates.length === 0 && (
        <p className="exercise-picker-meta">
          No training days yet. Add one for each workout in your week, in the order you train
          them.
        </p>
      )}

      {mesocycle.workout_templates
        .slice()
        .sort((a, b) => a.order_in_split - b.order_in_split)
        .map((template) => (
          <div key={template.id} className="template-card">
            <h3>{template.name}</h3>
            <ul>
              {template.exercises
                .slice()
                .sort((a, b) => a.order_in_workout - b.order_in_workout)
                .map((te, index, ordered) => (
                  <li key={te.id}>
                    <span className="template-exercise-name">{te.exercise_name}</span>
                    {!isLocked && (
                      <span className="template-exercise-actions">
                        <button
                          type="button"
                          className="order-button"
                          aria-label={`Move ${te.exercise_name} up`}
                          disabled={index === 0}
                          onClick={() =>
                            withErrorHandling(async () => {
                              await reorderTemplateExercise(te.id, index, token);
                              await refresh();
                            })
                          }
                        >
                          ↑
                        </button>
                        <button
                          type="button"
                          className="order-button"
                          aria-label={`Move ${te.exercise_name} down`}
                          disabled={index === ordered.length - 1}
                          onClick={() =>
                            withErrorHandling(async () => {
                              await reorderTemplateExercise(te.id, index + 2, token);
                              await refresh();
                            })
                          }
                        >
                          ↓
                        </button>
                        <button
                          type="button"
                          className="link-button"
                          onClick={() =>
                            withErrorHandling(async () => {
                              await removeTemplateExercise(te.id, token);
                              await refresh();
                            })
                          }
                        >
                          Remove
                        </button>
                      </span>
                    )}
                  </li>
                ))}
            </ul>
            {!isLocked && (
              addingExerciseToTemplateId === template.id ? (
                <>
                  <AddExerciseDropdown
                    exercises={exercises}
                    excludeIds={template.exercises.map((te) => te.exercise_id)}
                    onAdd={(exerciseId) =>
                      withErrorHandling(async () => {
                        await addTemplateExercise(template.id, exerciseId, token);
                        setAddingExerciseToTemplateId(null);
                        await refresh();
                      })
                    }
                  />
                  <button
                    type="button"
                    className="link-button"
                    onClick={() => setAddingExerciseToTemplateId(null)}
                  >
                    Cancel
                  </button>
                </>
              ) : (
                <button
                  type="button"
                  className="link-button"
                  onClick={() => setAddingExerciseToTemplateId(template.id)}
                >
                  + Add exercise
                </button>
              )
            )}
            {!isLocked && (
              <button
                type="button"
                className="link-button"
                onClick={() =>
                  withErrorHandling(async () => {
                    await removeWorkoutTemplate(template.id, token);
                    await refresh();
                  })
                }
              >
                Remove training day
              </button>
            )}
          </div>
        ))}

      {!isLocked &&
        (isAddingTemplate ? (
          <div className="template-card">
            <label>
              Training day name
              <input
                value={newTemplateName}
                onChange={(e) => setNewTemplateName(e.target.value)}
              />
            </label>
            <ExercisePicker
              exercises={exercises}
              selectedIds={newTemplateExerciseIds}
              onChange={setNewTemplateExerciseIds}
            />
            <button
              type="button"
              onClick={handleAddTemplate}
              disabled={!newTemplateName || newTemplateExerciseIds.length === 0}
            >
              Add training day
            </button>
            <button type="button" className="link-button" onClick={() => setIsAddingTemplate(false)}>
              Cancel
            </button>
          </div>
        ) : (
          <button type="button" onClick={() => setIsAddingTemplate(true)}>
            + Add training day
          </button>
        ))}
    </div>
  );
}

// Step 1 asks for three things only. Training days come next, on the draft's
// own page, so nothing about the week's shape has to be decided up front.
function NewMesocycleForm({
  token,
  onCreated,
  onCancel,
}: {
  token: string;
  onCreated: (mesocycle: Mesocycle) => void;
  onCancel: () => void;
}) {
  const [name, setName] = useState("");
  const [numberOfWeeks, setNumberOfWeeks] = useState(8);
  const [finalWeekStrategy, setFinalWeekStrategy] = useState(FINAL_WEEK_STRATEGIES[0]);
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const canSubmit = name.trim() !== "" && numberOfWeeks >= 4 && numberOfWeeks <= 12;

  async function handleSubmit() {
    if (!canSubmit) return;
    setError(null);
    setIsSubmitting(true);
    try {
      const mesocycle = await createMesocycle(
        { name, number_of_weeks: numberOfWeeks, final_week_strategy: finalWeekStrategy },
        token
      );
      onCreated(mesocycle);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong.");
      setIsSubmitting(false);
    }
  }

  return (
    <div className="builder-screen">
      <h1>New mesocycle</h1>
      <p className="exercise-picker-meta">You'll add training days and exercises next.</p>
      {error && <p className="auth-error">{error}</p>}
      <label>
        Name
        <input value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <label>
        Length (weeks, 4–12)
        <input
          type="number"
          min={4}
          max={12}
          value={numberOfWeeks}
          onChange={(e) => setNumberOfWeeks(Number(e.target.value))}
        />
      </label>
      <label>
        Final week
        <select value={finalWeekStrategy} onChange={(e) => setFinalWeekStrategy(e.target.value)}>
          {FINAL_WEEK_STRATEGIES.map((s) => (
            <option key={s} value={s}>
              {finalWeekLabel(s)}
            </option>
          ))}
        </select>
      </label>
      <button type="button" disabled={!canSubmit || isSubmitting} onClick={handleSubmit}>
        {isSubmitting ? "Creating…" : "Create draft"}
      </button>
      {/* Nothing is saved until "Create draft", so cancelling just leaves. */}
      <button type="button" className="link-button" onClick={onCancel} disabled={isSubmitting}>
        Cancel
      </button>
    </div>
  );
}

export function MesocycleBuilderPage({
  mesocycleId,
  onCreated,
  onDone,
}: {
  mesocycleId: number | null;
  // Called once a new draft exists, so the app can move to its own address
  // and a refresh reopens the draft instead of an empty form.
  onCreated: (mesocycleId: number) => void;
  onDone: () => void;
}) {
  const { token } = useAuth();
  const [exercises, setExercises] = useState<Exercise[] | null>(null);
  const [mesocycle, setMesocycle] = useState<Mesocycle | null>(null);
  const [tab, setTab] = useState<"templates" | "prescriptions">("templates");
  const [error, setError] = useState<string | null>(null);
  const [isStarting, setIsStarting] = useState(false);

  useEffect(() => {
    if (!token) return;
    listExercises(token)
      .then(setExercises)
      .catch((err) => setError(err instanceof ApiError ? err.message : "Something went wrong."));
  }, [token]);

  useEffect(() => {
    if (!token || mesocycleId === null) return;
    getMesocycle(mesocycleId, token)
      .then(setMesocycle)
      .catch((err) => setError(err instanceof ApiError ? err.message : "Something went wrong."));
  }, [token, mesocycleId]);

  async function handleStart() {
    if (!token || !mesocycle) return;
    setError(null);
    setIsStarting(true);
    try {
      await startMesocycle(mesocycle.id, token);
      onDone();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong.");
    } finally {
      setIsStarting(false);
    }
  }

  if (!token || exercises === null || (mesocycleId !== null && mesocycle === null)) {
    return (
      <div className="builder-screen">
        {error ? <p className="auth-error">{error}</p> : <p>Loading…</p>}
      </div>
    );
  }

  if (mesocycle === null) {
    return (
      <NewMesocycleForm
        token={token}
        onCreated={(created) => {
          setMesocycle(created);
          setTab("templates");
          onCreated(created.id);
        }}
        onCancel={onDone}
      />
    );
  }

  return (
    <div className="builder-screen">
      <button type="button" className="link-button back-link" onClick={onDone}>
        ← Home
      </button>
      <h1>{mesocycle.name}</h1>
      <p className="card-meta">
        {mesocycle.number_of_weeks} weeks · Final week:{" "}
        {finalWeekLabel(mesocycle.final_week_strategy)} · {statusLabel(mesocycle.status)}
      </p>
      {error && <p className="auth-error">{error}</p>}

      <div className="builder-tabs">
        <button
          type="button"
          className={tab === "templates" ? "" : "link-button"}
          onClick={() => setTab("templates")}
        >
          Training days
        </button>
        <button
          type="button"
          className={tab === "prescriptions" ? "" : "link-button"}
          onClick={() => setTab("prescriptions")}
        >
          Prescriptions
        </button>
      </div>

      {tab === "templates" ? (
        <TemplatesSection
          mesocycle={mesocycle}
          exercises={exercises}
          token={token}
          onChanged={setMesocycle}
        />
      ) : (
        <PrescriptionsSection mesocycle={mesocycle} token={token} />
      )}

      {mesocycle.status === "draft" && (
        <button type="button" onClick={handleStart} disabled={isStarting}>
          {isStarting ? "Starting…" : "Start mesocycle"}
        </button>
      )}

      <button type="button" className="link-button" onClick={onDone}>
        Back to Home
      </button>
    </div>
  );
}
