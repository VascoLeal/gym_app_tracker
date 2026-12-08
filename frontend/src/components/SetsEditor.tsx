import { SET_TYPE_LABELS, SET_TYPES, TEMPOS } from "../constants";
import { copyOf, newDraftSet, type DraftSet } from "./draftSets";

type SharedField = "set_type" | "tempo" | "reps_min" | "reps_max";

// The value every set has for a field, or "" when they differ.
function shared(sets: DraftSet[], field: SharedField): string {
  return sets.every((s) => s[field] === sets[0][field]) ? sets[0][field] : "";
}

function SetTypeSelect({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
      {value === "" && (
        <option value="" disabled>
          Mixed types
        </option>
      )}
      {SET_TYPES.map((t) => (
        <option key={t} value={t}>
          {SET_TYPE_LABELS[t] ?? t}
        </option>
      ))}
    </select>
  );
}

function TempoSelect({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
      {value === "" && (
        <option value="" disabled>
          Mixed tempos
        </option>
      )}
      {TEMPOS.map((t) => (
        <option key={t} value={t}>
          {t} tempo
        </option>
      ))}
    </select>
  );
}

function RepsInput({
  label,
  value,
  placeholder,
  onChange,
}: {
  label: string;
  value: string;
  placeholder?: string;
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
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
      />
    </label>
  );
}

// Edits a week's sets on screen only; the parent saves them. Every set type
// and tempo is offered for every exercise: they describe how a set is
// prescribed, not the exercise.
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

  function updateEvery(patch: Partial<DraftSet>) {
    onChange(sets.map((s) => ({ ...s, ...patch })));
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
      {sets.length > 1 && (
        <fieldset className="set-fields every-set">
          <legend>All sets at once</legend>
          <SetTypeSelect
            label="Set type for every set"
            value={shared(sets, "set_type")}
            onChange={(value) => updateEvery({ set_type: value })}
          />
          <TempoSelect
            label="Tempo for every set"
            value={shared(sets, "tempo")}
            onChange={(value) => updateEvery({ tempo: value })}
          />
          <RepsInput
            label="Min reps"
            value={shared(sets, "reps_min")}
            placeholder="mixed"
            onChange={(value) => updateEvery({ reps_min: value })}
          />
          <RepsInput
            label="Max reps"
            value={shared(sets, "reps_max")}
            placeholder="mixed"
            onChange={(value) => updateEvery({ reps_max: value })}
          />
        </fieldset>
      )}

      {sets.map((set, index) => {
        const name = `Set ${index + 1}`;
        return (
          <fieldset key={set.key} className="set-fields" aria-label={name}>
            <legend>{name}</legend>
            <SetTypeSelect
              label={`${name} type`}
              value={set.set_type}
              onChange={(value) => update(index, { set_type: value })}
            />
            <TempoSelect
              label={`${name} tempo`}
              value={set.tempo}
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
