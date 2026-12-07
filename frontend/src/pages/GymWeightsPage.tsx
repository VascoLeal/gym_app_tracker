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

// Only hides "Add a tier"; the server enforces the limit, with the other rules.
const MAX_TIERS = 4;

function errorMessage(err: unknown): string {
  return err instanceof ApiError ? err.message : "Something went wrong.";
}

// Takes a comma as the decimal mark too ("1,25"), since phones set to
// Portuguese type one. Text inputs rather than number inputs, so that works
// the same on every phone.
function parseKg(text: string): number | null {
  const trimmed = text.trim();
  const value = Number(trimmed.replace(",", "."));
  return trimmed === "" || !Number.isFinite(value) ? null : value;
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

  return (
    <form className="gym-form" onSubmit={handleSubmit} noValidate>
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
      <p className="exercise-picker-meta">
        The first tier's “From” is the lightest weight. “Every” is the jump in total weight: with
        1.25 kg plates, a barbell goes up 2.5 kg, one plate on each side. Each tier runs until the
        next one starts.
      </p>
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

export function GymWeightsPage({ onDone }: { onDone: () => void }) {
  const { token } = useAuth();
  const [entries, setEntries] = useState<GymWeights[] | null>(null);
  // One card is edited at a time, so unsaved changes can't be lost by
  // opening another.
  const [editing, setEditing] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!token) return;
    listGymWeights(token)
      .then(setEntries)
      .catch((err) => setError(errorMessage(err)));
  }, [token]);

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
      <p className="exercise-picker-meta">
        The weights your gym has for each type of equipment, so the plan only suggests weights you
        can load. The progression engine starts using them in its next update.
      </p>
      {error && <p className="auth-error">{error}</p>}
      {entries === null && !error && <p>Loading…</p>}
      {entries?.map((entry) => (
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
