import { useEffect, useState, type FormEvent } from "react";
import { useAuth } from "../auth/AuthContext";
import { ApiError } from "../api/client";
import {
  listGymWeights,
  resetGymWeights,
  saveGymWeights,
  type GymWeights,
  type GymWeightTierInput,
} from "../api/gymWeights";
import { ConfirmButton } from "../components/ConfirmButton";
import { tierLabel, weightSample } from "../format";
import { parseKg } from "../numbers";

// Only hides "Add a tier"; the server enforces the limit, with the other rules.
const MAX_TIERS = 4;

// The page's explanation, in the author's words (C2).
const INTRO = [
  "The weights your gym has for each type of equipment, so the plan only suggests weights you have available to load.",
  "The first tier's “From” is the lightest weight.",
  "“Every” is the jump in total weight.",
  "Each tier runs until the next one starts.",
];

// A hint in each type's form, about that type only (C2). Other has none.
const HINTS: Record<string, string> = {
  Barbell: "With 1.25 kg plates, a barbell goes up 2.5 kg: one plate on each side.",
  Dumbbell:
    "Dumbbells every 1 kg up to 10 kg, then every 2 kg, are two tiers: from 1 kg every 1 kg, and from 10 kg every 2 kg.",
  "Cable Machine":
    "A stack goes up one plate at a time, and a small add-on weight makes the step smaller. With 5 kg plates and a 2.5 kg add-on: every 2.5 kg.",
  Machine:
    "Pin-loaded machines go up by their stack's plates. On plate-loaded ones, two 1.25 kg plates add 2.5 kg.",
  Kettlebell: "Kettlebells often jump 4 kg: from 8 kg, every 4 kg.",
  Plate: "For exercises that hold one plate: for example from 5 kg, every 5 kg.",
  Sled: "The empty sled counts: for example from 20 kg, every 10 kg.",
  Bodyweight: "For weight you add with a belt or a vest: for example from 2.5 kg, every 2.5 kg.",
  Band: "Bands aren't measured in kg, so there's usually nothing to set.",
  Bosu: "A Bosu isn't measured in kg, so there's usually nothing to set.",
};

function errorMessage(err: unknown): string {
  return err instanceof ApiError ? err.message : "Something went wrong.";
}

interface TierDraft {
  from: string;
  step: string;
}

function TiersForm({
  entry,
  onSaved,
  onCancel,
}: {
  entry: GymWeights;
  onSaved: (updated: GymWeights) => void;
  onCancel: () => void;
}) {
  const { token } = useAuth();
  const [tiers, setTiers] = useState<TierDraft[]>(() =>
    entry.tiers.map((t) => ({ from: String(t.from_weight), step: String(t.step) }))
  );
  const [error, setError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  const parsed = tiers.map((t) => ({ from_weight: parseKg(t.from), step: parseKg(t.step) }));
  const complete = parsed.every((t) => t.from_weight !== null && t.step !== null);

  function update(index: number, change: Partial<TierDraft>) {
    setTiers((current) => current.map((t, i) => (i === index ? { ...t, ...change } : t)));
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!token || !complete) return;
    setError(null);
    setIsSaving(true);
    try {
      onSaved(await saveGymWeights(entry.equipment_name, parsed as GymWeightTierInput[], token));
    } catch (err) {
      setError(errorMessage(err));
      setIsSaving(false);
    }
  }

  async function handleReset() {
    if (!token) return;
    setError(null);
    try {
      onSaved(await resetGymWeights(entry.equipment_name, token));
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  const hint = HINTS[entry.equipment_name];

  return (
    <form className="gym-form" onSubmit={handleSubmit} noValidate>
      {hint && <p className="exercise-picker-meta gym-hint">{hint}</p>}
      {tiers.map((tier, index) => (
        <fieldset key={index} className="tier-row">
          <legend>Tier {index + 1}</legend>
          <label>
            From (kg)
            <input
              type="text"
              inputMode="decimal"
              value={tier.from}
              onChange={(e) => update(index, { from: e.target.value })}
            />
          </label>
          <label>
            Every (kg)
            <input
              type="text"
              inputMode="decimal"
              value={tier.step}
              onChange={(e) => update(index, { step: e.target.value })}
            />
          </label>
          {tiers.length > 1 && (
            <button
              type="button"
              className="link-button"
              aria-label={`Remove tier ${index + 1}`}
              onClick={() => setTiers((current) => current.filter((_, i) => i !== index))}
            >
              Remove
            </button>
          )}
        </fieldset>
      ))}
      {tiers.length < MAX_TIERS && (
        <button
          type="button"
          className="link-button add-tier"
          onClick={() => setTiers((current) => [...current, { from: "", step: "" }])}
        >
          + Add a tier
        </button>
      )}
      {error && <p className="auth-error">{error}</p>}
      <button type="submit" disabled={!complete || isSaving}>
        {isSaving ? "Saving…" : "Save"}
      </button>
      <button type="button" className="link-button" disabled={isSaving} onClick={onCancel}>
        Cancel
      </button>
      {!entry.is_default && (
        <ConfirmButton
          label="Use the default"
          message={`Go back to the default weights for ${entry.equipment_name}? Your own tiers for it are removed.`}
          confirmLabel="Use the default"
          cancelLabel="Keep mine"
          onConfirm={handleReset}
        />
      )}
    </form>
  );
}

function GymWeightsCard({
  entry,
  isEditing,
  canEdit,
  onEdit,
  onSaved,
  onCancel,
}: {
  entry: GymWeights;
  isEditing: boolean;
  canEdit: boolean;
  onEdit: () => void;
  onSaved: (updated: GymWeights) => void;
  onCancel: () => void;
}) {
  return (
    <section className="template-card gym-card" aria-label={entry.equipment_name}>
      <div className="gym-card-header">
        <h3>{entry.equipment_name}</h3>
        <span className={entry.is_default ? "set-badge" : "set-badge gym-own"}>
          {entry.is_default ? "Default" : "Your gym"}
        </span>
      </div>
      {isEditing ? (
        <TiersForm entry={entry} onSaved={onSaved} onCancel={onCancel} />
      ) : (
        <>
          <ul className="gym-tiers">
            {entry.tiers.map((tier) => (
              <li key={tier.from_weight}>
                <span className="set-label">{tierLabel(tier)}</span>
                <span className="set-target">{weightSample(tier.sample)}</span>
              </li>
            ))}
          </ul>
          <button
            type="button"
            className="link-button gym-edit"
            aria-label={`Edit ${entry.equipment_name}`}
            disabled={!canEdit}
            onClick={onEdit}
          >
            Edit
          </button>
        </>
      )}
    </section>
  );
}

// The types the athlete has set for their gym show as cards. Every other
// type waits in one "Set weights for…" list, so the page doesn't open on
// eleven cards nobody uses (C3). Choosing one opens its form with the
// default filled in: Save makes it a card, Cancel puts it back in the list.
export function GymWeightsPage({ onDone }: { onDone: () => void }) {
  const { token } = useAuth();
  const [entries, setEntries] = useState<GymWeights[] | null>(null);
  // One card is edited at a time, so unsaved changes can't be lost by
  // opening another. The list waits too.
  const [editing, setEditing] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!token) return;
    listGymWeights(token)
      .then(setEntries)
      .catch((err) => setError(errorMessage(err)));
  }, [token]);

  const own = entries?.filter((e) => !e.is_default) ?? [];
  const others = entries?.filter((e) => e.is_default) ?? [];
  // A type chosen from the list, open with its default until it's saved or
  // cancelled.
  const settingUp = others.find((e) => e.equipment_name === editing);

  function handleSaved(updated: GymWeights) {
    setEntries(
      (current) =>
        current?.map((e) => (e.equipment_name === updated.equipment_name ? updated : e)) ?? null
    );
    setEditing(null);
  }

  return (
    <div className="builder-screen">
      <button type="button" className="link-button back-link" onClick={onDone}>
        ← Home
      </button>
      <h1>Gym weights</h1>
      <div className="exercise-picker-meta gym-intro">
        {INTRO.map((line) => (
          <p key={line}>{line}</p>
        ))}
      </div>
      {error && <p className="auth-error">{error}</p>}
      {entries === null && !error && <p>Loading…</p>}
      {others.length > 0 && (
        <select
          aria-label="Set weights for"
          value=""
          disabled={editing !== null}
          onChange={(e) => setEditing(e.target.value)}
        >
          <option value="" disabled>
            Set weights for…
          </option>
          {others.map((entry) => (
            <option key={entry.equipment_name} value={entry.equipment_name}>
              {entry.equipment_name}
            </option>
          ))}
        </select>
      )}
      {/* Right under the list, where the athlete is looking. */}
      {settingUp && (
        <GymWeightsCard
          entry={settingUp}
          isEditing
          canEdit={false}
          onEdit={() => {}}
          onSaved={handleSaved}
          onCancel={() => setEditing(null)}
        />
      )}
      {own.map((entry) => (
        <GymWeightsCard
          key={entry.equipment_name}
          entry={entry}
          isEditing={editing === entry.equipment_name}
          canEdit={editing === null}
          onEdit={() => setEditing(entry.equipment_name)}
          onSaved={handleSaved}
          onCancel={() => setEditing(null)}
        />
      ))}
    </div>
  );
}
