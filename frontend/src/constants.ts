// Mirrors app/infrastructure/seed_data.py's reference-table seed values.
// Hand-mirrored like the API types — nothing enforces this stays in sync.
export const SET_TYPES = [
  "warmup_set",
  "straight_set",
  "super_set",
  "circuit_set",
  "drop_set",
  "pyramid_set",
  "myo_rep_set",
];

// The backend decides what a warm-up means for training (no target RPE,
// ignored by progression). The workout screen only uses this to hide the
// RPE input, since the server never asks for one on these sets.
export const WARMUP_SET = "warmup_set";

export const SET_TYPE_LABELS: Record<string, string> = {
  warmup_set: "Warm-up",
  straight_set: "Straight",
  super_set: "Superset",
  circuit_set: "Circuit",
  drop_set: "Drop set",
  pyramid_set: "Pyramid",
  myo_rep_set: "Myo-reps",
};

export const TEMPOS = ["normal", "slow", "explosive", "paused"];

// What a mesocycle's last week does. Only reduced_load and rest make it a
// deload; the backend decides what each one means for training.
export const FINAL_WEEK_STRATEGIES = ["normal", "reduced_load", "rest", "strength_test"];

export const FINAL_WEEK_LABELS: Record<string, string> = {
  normal: "Normal week",
  reduced_load: "Reduced load (deload)",
  rest: "Rest (deload)",
  strength_test: "Strength test",
};

// How the final week is named in a list of weeks ("Week 8 · Strength test").
// A normal final week isn't named: it's just another week.
export const FINAL_WEEK_TAGS: Record<string, string> = {
  reduced_load: "Reduced load",
  rest: "Rest",
  strength_test: "Strength test",
};

// Who owns a week's plan, as the planning screens label it. The engine's
// weeks before a workout are a preview, not a promise (D2).
export const PLAN_SOURCE_LABELS: Record<string, string> = {
  athlete: "Yours",
  projected: "Preview",
  adjusted: "Adjusted",
};

export const EQUIPMENT = [
  "Barbell",
  "Dumbbell",
  "Cable Machine",
  "Machine",
  "Bodyweight",
  "Band",
  "Bosu",
  "Kettlebell",
  "Plate",
  "Sled",
  "Other",
];

export const MOVEMENT_CATEGORIES = [
  "horizontal_push",
  "vertical_push",
  "horizontal_pull",
  "vertical_pull",
  "squat_knee_dominant",
  "squat_hip_dominant",
  "hip_extension",
  "knee_flexion",
  "other",
];

export const EXERCISE_TYPES = ["compound", "isolation", "warmup"];

// The muscles an exercise can be linked to. These are the top-level rows of
// the backend's muscle table (app/infrastructure/seed_data.py, COARSE_MUSCLES);
// finer muscles exist there as children but aren't offered yet.
export const MUSCLES = [
  "Chest",
  "Back",
  "Shoulders",
  "Biceps",
  "Triceps",
  "Core",
  "Glutes",
  "Quadriceps",
  "Hamstrings",
  "Calves",
  "Tibialis",
  "Full Body",
  "Other",
];

// Simplified tiers for the authoring form's muscle-contribution picker —
// a personal-scale library doesn't need the friction of typing an exact
// float per muscle. Still stores as the same numeric `contribution` the
// domain model expects (see domain/exercise.py's MuscleContribution).
export const MUSCLE_CONTRIBUTION_TIERS = [
  { label: "Primary", value: 1.0 },
  { label: "Secondary", value: 0.5 },
  { label: "Tertiary", value: 0.3 },
] as const;
