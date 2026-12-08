import { apiFetch } from "./client";

// Mirrors app/api/schemas.py — PrescribedSetResponse / SetPerformanceResponse /
// PerformedExerciseResponse / WorkoutSessionResponse.
export interface PrescribedSet {
  id: number;
  set_number: number;
  set_type: string;
  tempo: string;
  rep_range_min: number;
  rep_range_max: number;
  target_rpe: number | null;
  target_weight: number | null;
}

export interface SetPerformance {
  id: number;
  set_prescription_id: number | null;
  set_number: number;
  actual_weight: number | null;
  actual_reps: number | null;
  actual_rpe: number | null;
  notes: string | null;
}

export interface PerformedExercise {
  id: number;
  template_exercise_id: number | null;
  exercise_id: number;
  exercise_name: string;
  order_performed: number;
  // Who set this week's targets, and the engine's reason for them (see
  // ExercisePrescription in mesocycles.ts). Null when nothing was planned.
  plan_source: "athlete" | "projected" | "adjusted" | null;
  plan_reason: string | null;
  prescribed_sets: PrescribedSet[];
  performed_sets: SetPerformance[];
}

export interface WorkoutSession {
  id: number;
  mesocycle_id: number;
  week_id: number;
  week_number: number;
  workout_template_id: number;
  workout_template_name: string;
  day_number: number;
  training_days_per_week: number;
  status: "in_progress" | "completed" | "abandoned";
  started_at: string;
  completed_at: string | null;
  performed_exercises: PerformedExercise[];
}

export interface LogSetInput {
  set_prescription_id?: number | null;
  actual_weight?: number | null;
  actual_reps?: number | null;
  actual_rpe?: number | null;
  notes?: string | null;
}

export function startSession(mesocycleId: number, token: string): Promise<WorkoutSession> {
  return apiFetch<WorkoutSession>(`/mesocycles/${mesocycleId}/sessions/start`, {
    method: "POST",
    token,
  });
}

export function getSession(sessionId: number, token: string): Promise<WorkoutSession> {
  return apiFetch<WorkoutSession>(`/workout-sessions/${sessionId}`, { token });
}

export function logSet(
  performedExerciseId: number,
  body: LogSetInput,
  token: string
): Promise<SetPerformance> {
  return apiFetch<SetPerformance>(`/performed-exercises/${performedExerciseId}/sets`, {
    method: "POST",
    body,
    token,
  });
}

// Every value of a logged set, as corrected: one left out is cleared. The set
// stays paired with the planned set it was logged against.
export interface CorrectLoggedSetInput {
  actual_weight: number | null;
  actual_reps: number | null;
  actual_rpe: number | null;
  notes: string | null;
}

export function correctLoggedSet(
  setPerformanceId: number,
  body: CorrectLoggedSetInput,
  token: string
): Promise<SetPerformance> {
  return apiFetch<SetPerformance>(`/set-performances/${setPerformanceId}`, {
    method: "PUT",
    body,
    token,
  });
}

// Unlogs a set: its planned set shows as not logged again.
export function removeLoggedSet(setPerformanceId: number, token: string): Promise<void> {
  return apiFetch<void>(`/set-performances/${setPerformanceId}`, { method: "DELETE", token });
}

export function completeSession(sessionId: number, token: string): Promise<WorkoutSession> {
  return apiFetch<WorkoutSession>(`/workout-sessions/${sessionId}/complete`, {
    method: "POST",
    token,
  });
}

export function abandonSession(sessionId: number, token: string): Promise<WorkoutSession> {
  return apiFetch<WorkoutSession>(`/workout-sessions/${sessionId}/abandon`, {
    method: "POST",
    token,
  });
}
