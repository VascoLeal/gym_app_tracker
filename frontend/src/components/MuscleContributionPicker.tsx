import { MUSCLES, MUSCLE_CONTRIBUTION_TIERS } from "../constants";
import type { MuscleContributionInput } from "../api/exercises";

function isTierValue(value: number): boolean {
  return MUSCLE_CONTRIBUTION_TIERS.some((tier) => tier.value === value);
}

// One row per muscle. A muscle this exercise doesn't train stays at "—";
// picking a tier records its numeric contribution. A value that isn't one of
// the tiers (0.4, say, from the 2026-12 muscle merge) is shown as its own
// option, so saving the form keeps it instead of silently clearing it.
export function MuscleContributionPicker({
  selections,
  onChange,
}: {
  selections: MuscleContributionInput[];
  onChange: (selections: MuscleContributionInput[]) => void;
}) {
  const contributionByName = new Map(selections.map((s) => [s.muscle_name, s.contribution]));

  function setContribution(muscleName: string, value: number | null) {
    const next = selections.filter((s) => s.muscle_name !== muscleName);
    if (value !== null) {
      next.push({ muscle_name: muscleName, contribution: value });
    }
    onChange(next);
  }

  return (
    <div className="muscle-picker">
      {MUSCLES.map((muscle) => {
        const current = contributionByName.get(muscle);
        return (
          <label key={muscle} className="muscle-picker-row">
            <span>{muscle}</span>
            <select
              value={current ?? ""}
              onChange={(e) =>
                setContribution(muscle, e.target.value === "" ? null : Number(e.target.value))
              }
            >
              <option value="">—</option>
              {MUSCLE_CONTRIBUTION_TIERS.map((tier) => (
                <option key={tier.label} value={tier.value}>
                  {tier.label}
                </option>
              ))}
              {current !== undefined && !isTierValue(current) && (
                <option value={current}>Custom ({current})</option>
              )}
            </select>
          </label>
        );
      })}
    </div>
  );
}
