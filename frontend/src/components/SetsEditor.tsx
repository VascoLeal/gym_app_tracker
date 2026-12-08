import { SET_TYPE_LABELS, SET_TYPES, TEMPO_LABELS, TEMPOS } from "../constants";
import { copyOf, newDraftSet, type DraftSet } from "./draftSets";

// A labelled choice, like "Set type" or "Tempo" above its box (B4).
function Choice({
  label,
  value,
  options,
  labels,
  onChange,
}: {
  label: string;
  value: string;
  options: string[];
  labels: Record<string, string>;
  onChange: (value: string) => void;
}) {
  return (
    <label className="set-fields-choice">
      {label}
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map((option) => (
          <option key={option} value={option}>
            {labels[option] ?? option}
          </option>
        ))}
      </select>
    </label>
  );
}

function RepsInput({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <label>
      {label}
      <input
        type="number"
        inputMode="numeric"
        min={1}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
    </label>
  );
}

// Edits a week's sets on screen only; the parent saves them. Every set type
// and tempo is offered for every exercise: they describe how a set is
// prescribed, not the exercise. Sets are filled in one by one: a new set
// copies the one before, and Duplicate copies any set. There's no row that
// changes every set at once any more (removed in N2, B3), since most weeks
// mix set types, tempos and rep ranges.
export function SetsEditor({
  sets,
  onChange,
}: {
  sets: DraftSet[];
  onChange: (sets: DraftSet[]) => void;
}) {
  function update(index: number, patch: Partial<DraftSet>) {
    onChange(sets.map((s, i) => (i === index ? { ...s, ...patch } : s)));
  }

  // The copy goes right after the set it copies, so a second warm-up stays
  // with the first.
  function duplicate(index: number) {
    onChange([...sets.slice(0, index + 1), copyOf(sets[index]), ...sets.slice(index + 1)]);
  }

  function remove(index: number) {
    onChange(sets.filter((_, i) => i !== index));
  }

  // A new set starts as a copy of the last one: most sets repeat the one
  // before, so usually nothing needs changing.
  function addSet() {
    const last = sets[sets.length - 1];
    onChange([...sets, last ? copyOf(last) : newDraftSet()]);
  }

  return (
    <div className="sets-editor">
      {sets.map((set, index) => {
        const name = `Set ${index + 1}`;
        return (
          <fieldset key={set.key} className="set-fields" aria-label={name}>
            <legend>{name}</legend>
            <Choice
              label="Set type"
              value={set.set_type}
              options={SET_TYPES}
              labels={SET_TYPE_LABELS}
              onChange={(value) => update(index, { set_type: value })}
            />
            <Choice
              label="Tempo"
              value={set.tempo}
              options={TEMPOS}
              labels={TEMPO_LABELS}
              onChange={(value) => update(index, { tempo: value })}
            />
            <RepsInput
              label="Min reps"
              value={set.reps_min}
              onChange={(value) => update(index, { reps_min: value })}
            />
            <RepsInput
              label="Max reps"
              value={set.reps_max}
              onChange={(value) => update(index, { reps_max: value })}
            />
            <label className="set-fields-weight">
              kg
              <input
                type="text"
                inputMode="decimal"
                placeholder="optional"
                value={set.weight}
                onChange={(e) => update(index, { weight: e.target.value })}
              />
            </label>
            <div className="set-fields-actions">
              <button type="button" className="small-button" onClick={() => duplicate(index)}>
                Duplicate
              </button>
              <button
                type="button"
                className="small-button"
                disabled={sets.length === 1}
                onClick={() => remove(index)}
              >
                Remove
              </button>
            </div>
          </fieldset>
        );
      })}

      <button type="button" onClick={addSet}>
        Add set
      </button>
    </div>
  );
}
