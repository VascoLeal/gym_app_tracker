import type { Exercise } from "../api/exercises";

// A plain checkbox list of the whole library, in the server's order (by
// name). That suited the original 8 exercises. With N4's 56 it runs to
// several phone screens, flagged in docs/project-brief.md (2026-12-09).
export function ExercisePicker({
  exercises,
  selectedIds,
  onChange,
}: {
  exercises: Exercise[];
  selectedIds: number[];
  onChange: (ids: number[]) => void;
}) {
  function toggle(id: number) {
    onChange(
      selectedIds.includes(id) ? selectedIds.filter((x) => x !== id) : [...selectedIds, id]
    );
  }

  return (
    <div className="exercise-picker">
      {exercises.map((exercise) => (
        <label key={exercise.id} className="exercise-picker-row">
          <input
            type="checkbox"
            checked={selectedIds.includes(exercise.id)}
            onChange={() => toggle(exercise.id)}
          />
          {exercise.name} <span className="exercise-picker-meta">({exercise.equipment_name})</span>
        </label>
      ))}
    </div>
  );
}
