import { apiFetch } from "./client";

// Mirrors app/api/schemas.py — WeekResponse / TemplateExerciseResponse /
// WorkoutTemplateResponse / MesocycleResponse. Hand-mirrored like auth.ts;
// same "nothing enforces this stays in sync" caveat applies.
export interface Week {
  id: number;
  week_number: number;
  is_deload: boolean;
  target_rpe: number | null;
}

export interface TemplateExercise {
  id: number;
  exercise_id: number;
  exercise_name: string;
  order_in_workout: number;
}

export interface WorkoutTemplate {
  id: number;
  name: string;
  order_in_split: number;
  exercises: TemplateExercise[];
}

export interface Mesocycle {
  id: number;
  athlete_id: number;
  name: string;
  number_of_weeks: number;
  final_week_strategy: string;
  status: "draft" | "active" | "completed" | "abandoned";
  sessions_completed: number;
  // The next (or in-progress) session's place: "Week 3 · Day 2 of 4".
  // current_day_number is null when there's no next session.
  current_week_number: number;
  current_day_number: number | null;
  training_days_per_week: number;
  next_workout_template_id: number | null;
  in_progress_session_id: number | null;
  weeks: Week[];
  workout_templates: WorkoutTemplate[];
}

export interface SetPrescription {
  id: number;
  set_number: number;
  set_type: string;
  tempo: string;
  rep_range_min: number;
  rep_range_max: number;
  target_rpe: number | null;
  target_weight: number | null;
}

export interface ExercisePrescription {
  id: number;
  template_exercise_id: number;
  week_id: number;
  notes: string;
  // Who owns the week's plan: the athlete (typed or edited), or the
  // progression engine, as a preview ("projected") or after a workout
  // ("adjusted"). reason is the engine's explanation, null for the athlete's.
  source: "athlete" | "projected" | "adjusted";
  reason: string | null;
  // True once this training day's workout for this week is completed: the
  // plan is history then, and the server refuses changes to it.
  trained: boolean;
  sets: SetPrescription[];
}

// One row of a mesocycle's session history (GET /mesocycles/{id}/sessions).
// The sets themselves come from getSession.
export interface SessionSummary {
  id: number;
  week_number: number;
  day_number: number;
  training_days_per_week: number;
  workout_template_name: string;
  status: "in_progress" | "completed" | "abandoned";
  sets_logged: number;
}

export interface WorkoutTemplateInput {
  name: string;
  order_in_split: number;
  exercise_ids: number[];
}

export interface SetPrescriptionInput {
  set_type: string;
  tempo: string;
  rep_range_min: number;
  rep_range_max: number;
  target_weight?: number | null;
}

// One set in a save of a whole week: with its id if it already exists, so
// the server updates it in place, and without one if it's new.
export interface SetToSave extends SetPrescriptionInput {
  id?: number;
}

// In the order Home shows them: active, then drafts (the first is up next),
// then finished ones.
export function listMyMesocycles(token: string): Promise<Mesocycle[]> {
  return apiFetch<Mesocycle[]>("/me/mesocycles", { token });
}

export function getMesocycle(mesocycleId: number, token: string): Promise<Mesocycle> {
  return apiFetch<Mesocycle>(`/mesocycles/${mesocycleId}`, { token });
}

export function createMesocycle(
  body: {
    name: string;
    number_of_weeks: number;
    final_week_strategy: string;
    workout_templates?: WorkoutTemplateInput[];
  },
  token: string
): Promise<Mesocycle> {
  return apiFetch<Mesocycle>("/mesocycles", { method: "POST", body, token });
}

export function editMesocycle(
  mesocycleId: number,
  body: { name?: string; number_of_weeks?: number; final_week_strategy?: string },
  token: string
): Promise<Mesocycle> {
  return apiFetch<Mesocycle>(`/mesocycles/${mesocycleId}`, { method: "PATCH", body, token });
}

export function startMesocycle(mesocycleId: number, token: string): Promise<Mesocycle> {
  return apiFetch<Mesocycle>(`/mesocycles/${mesocycleId}/start`, { method: "POST", token });
}

// Ends the active mesocycle. keepAsHistory=true keeps it as abandoned
// history; false deletes it and every workout logged in it. Either way a
// workout still in progress is closed.
export function stopMesocycle(
  mesocycleId: number,
  keepAsHistory: boolean,
  token: string
): Promise<void> {
  return apiFetch<void>(`/mesocycles/${mesocycleId}/stop`, {
    method: "POST",
    body: { keep_as_history: keepAsHistory },
    token,
  });
}

// For anything not active (drafts, finished mesocycles).
export function deleteMesocycle(mesocycleId: number, token: string): Promise<void> {
  return apiFetch<void>(`/mesocycles/${mesocycleId}`, { method: "DELETE", token });
}

// Moves a draft within the list of drafts; position 1 is up next.
export function reorderDraft(
  mesocycleId: number,
  newPosition: number,
  token: string
): Promise<Mesocycle[]> {
  return apiFetch<Mesocycle[]>(`/mesocycles/${mesocycleId}/order`, {
    method: "PATCH",
    body: { new_position: newPosition },
    token,
  });
}

export function listMesocycleSessions(
  mesocycleId: number,
  token: string
): Promise<SessionSummary[]> {
  return apiFetch<SessionSummary[]>(`/mesocycles/${mesocycleId}/sessions`, { token });
}

export function addWorkoutTemplate(
  mesocycleId: number,
  body: { name: string; order_in_split: number; exercise_ids: number[] },
  token: string
): Promise<WorkoutTemplate> {
  return apiFetch<WorkoutTemplate>(`/mesocycles/${mesocycleId}/workout-templates`, {
    method: "POST",
    body,
    token,
  });
}

export function editWorkoutTemplate(
  workoutTemplateId: number,
  body: { name: string },
  token: string
): Promise<WorkoutTemplate> {
  return apiFetch<WorkoutTemplate>(`/workout-templates/${workoutTemplateId}`, {
    method: "PATCH",
    body,
    token,
  });
}

export function reorderWorkoutTemplate(
  workoutTemplateId: number,
  newPosition: number,
  token: string
): Promise<WorkoutTemplate[]> {
  return apiFetch<WorkoutTemplate[]>(`/workout-templates/${workoutTemplateId}/order`, {
    method: "PATCH",
    body: { new_position: newPosition },
    token,
  });
}

export function removeWorkoutTemplate(workoutTemplateId: number, token: string): Promise<void> {
  return apiFetch<void>(`/workout-templates/${workoutTemplateId}`, {
    method: "DELETE",
    token,
  });
}

export function addTemplateExercise(
  workoutTemplateId: number,
  exerciseId: number,
  token: string
): Promise<TemplateExercise> {
  return apiFetch<TemplateExercise>(`/workout-templates/${workoutTemplateId}/exercises`, {
    method: "POST",
    body: { exercise_id: exerciseId },
    token,
  });
}

export function editTemplateExercise(
  templateExerciseId: number,
  exerciseId: number,
  token: string
): Promise<TemplateExercise> {
  return apiFetch<TemplateExercise>(`/template-exercises/${templateExerciseId}`, {
    method: "PATCH",
    body: { exercise_id: exerciseId },
    token,
  });
}

export function reorderTemplateExercise(
  templateExerciseId: number,
  newPosition: number,
  token: string
): Promise<TemplateExercise[]> {
  return apiFetch<TemplateExercise[]>(`/template-exercises/${templateExerciseId}/order`, {
    method: "PATCH",
    body: { new_position: newPosition },
    token,
  });
}

export function removeTemplateExercise(templateExerciseId: number, token: string): Promise<void> {
  return apiFetch<void>(`/template-exercises/${templateExerciseId}`, {
    method: "DELETE",
    token,
  });
}

export function addPrescription(
  templateExerciseId: number,
  body: { week_id: number; notes?: string; sets: SetPrescriptionInput[] },
  token: string
): Promise<ExercisePrescription> {
  return apiFetch<ExercisePrescription>(`/template-exercises/${templateExerciseId}/prescriptions`, {
    method: "POST",
    body,
    token,
  });
}

export function editPrescriptionNotes(
  exercisePrescriptionId: number,
  notes: string,
  token: string
): Promise<ExercisePrescription> {
  return apiFetch<ExercisePrescription>(`/exercise-prescriptions/${exercisePrescriptionId}`, {
    method: "PATCH",
    body: { notes },
    token,
  });
}

export function removePrescription(exercisePrescriptionId: number, token: string): Promise<void> {
  return apiFetch<void>(`/exercise-prescriptions/${exercisePrescriptionId}`, {
    method: "DELETE",
    token,
  });
}

// Saves a week's sets in one request: exactly these, in this order. The week
// becomes the athlete's, and the engine rebuilds the weeks after it.
export function saveSets(
  exercisePrescriptionId: number,
  sets: SetToSave[],
  token: string
): Promise<ExercisePrescription> {
  return apiFetch<ExercisePrescription>(`/exercise-prescriptions/${exercisePrescriptionId}/sets`, {
    method: "PUT",
    body: { sets },
    token,
  });
}

// Reset to auto: hands a week the athlete owns back to the engine. Returns
// the engine's plan for it, or null when the engine leaves it empty.
export function resetPrescription(
  exercisePrescriptionId: number,
  token: string
): Promise<ExercisePrescription | null> {
  return apiFetch<ExercisePrescription | null>(
    `/exercise-prescriptions/${exercisePrescriptionId}/reset`,
    { method: "POST", token }
  );
}

export function listWeekPrescriptions(
  weekId: number,
  token: string
): Promise<ExercisePrescription[]> {
  return apiFetch<ExercisePrescription[]>(`/weeks/${weekId}/prescriptions`, { token });
}
