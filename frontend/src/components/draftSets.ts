import type { SetPrescription, SetToSave } from "../api/mesocycles";
import { parseKg, parseWholeNumber } from "../numbers";

// One set while it's being edited. Numbers stay as typed until Save, so a
// box can be cleared and retyped, and a weight can use a comma ("11,25").
// `id` is there only for a set that's already saved, so the server updates
// it in place; `key` tells rows apart on screen, new ones included.
export interface DraftSet {
  key: string;
  id?: number;
  set_type: string;
  tempo: string;
  reps_min: string;
  reps_max: string;
  weight: string;
}

let lastKey = 0;
function newKey(): string {
  lastKey += 1;
  return `set-${lastKey}`;
}

export function newDraftSet(): DraftSet {
  return {
    key: newKey(),
    set_type: "straight_set",
    tempo: "normal",
    reps_min: "8",
    reps_max: "12",
    weight: "",
  };
}

export function draftFrom(set: SetPrescription): DraftSet {
  return {
    key: newKey(),
    id: set.id,
    set_type: set.set_type,
    tempo: set.tempo,
    reps_min: String(set.rep_range_min),
    reps_max: String(set.rep_range_max),
    weight: set.target_weight != null ? String(set.target_weight) : "",
  };
}

// A copy of a set as a new one: same values, no id.
export function copyOf(set: DraftSet): DraftSet {
  return { ...set, key: newKey(), id: undefined };
}

// The sets as the server takes them, or what to fix first. Only checks that
// the boxes hold numbers: the server checks the rest (reps of at least 1,
// a lower number that isn't above the upper one …) and says what's wrong.
export function readDraftSets(sets: DraftSet[]): { sets: SetToSave[] } | { problem: string } {
  const read: SetToSave[] = [];
  for (const [index, set] of sets.entries()) {
    const repRangeMin = parseWholeNumber(set.reps_min);
    const repRangeMax = parseWholeNumber(set.reps_max);
    if (repRangeMin === null || repRangeMax === null) {
      return { problem: `Set ${index + 1}: reps must be whole numbers.` };
    }
    const weight = set.weight.trim() === "" ? null : parseKg(set.weight);
    if (set.weight.trim() !== "" && weight === null) {
      return { problem: `Set ${index + 1}: the weight isn't a number.` };
    }
    read.push({
      ...(set.id !== undefined ? { id: set.id } : {}),
      set_type: set.set_type,
      tempo: set.tempo,
      rep_range_min: repRangeMin,
      rep_range_max: repRangeMax,
      target_weight: weight,
    });
  }
  return { sets: read };
}
