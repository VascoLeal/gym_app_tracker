// Display helpers shared by the Home, viewer and workout screens. They only
// format what the server already decided; no training rules live here.
import type { Mesocycle, Week } from "./api/mesocycles";
import type { PrescribedSet, SetPerformance } from "./api/sessions";
import { FINAL_WEEK_LABELS, SET_TYPE_LABELS, TEMPO_LABELS } from "./constants";

// "Week 3 · Day 2 of 4". Weeks count sessions, not calendar time, so this
// never shows a date.
export function positionLabel(week: number, day: number, daysPerWeek: number): string {
  return `Week ${week} · Day ${day} of ${daysPerWeek}`;
}

export function finalWeekLabel(strategy: string): string {
  return FINAL_WEEK_LABELS[strategy] ?? strategy;
}

// "1 week", "4 weeks".
export function weeksLabel(weeks: number): string {
  return weeks === 1 ? "1 week" : `${weeks} weeks`;
}

// "week 2" or "weeks 2–5", for a sentence that names a run of weeks. A
// block can be 2 weeks long, so the run can be a single week.
export function weekRange(first: number, last: number): string {
  return first === last ? `week ${first}` : `weeks ${first}–${last}`;
}

type WeekContext = Pick<Mesocycle, "number_of_weeks" | "final_week_strategy">;

function isFinalWeek(week: Week, mesocycle: WeekContext): boolean {
  return week.week_number === mesocycle.number_of_weeks;
}

// A week's heading in a plan: "Week 3 · RPE 8", or "Week 8 · Strength test ·
// RPE 10" for a final week that isn't a normal one. A normal final week is
// just another week, so it isn't named.
export function weekTitle(week: Week, mesocycle: WeekContext): string {
  const strategy = mesocycle.final_week_strategy;
  const tag =
    isFinalWeek(week, mesocycle) && strategy !== "normal" ? finalWeekLabel(strategy) : undefined;
  return [
    `Week ${week.week_number}`,
    tag,
    week.target_rpe != null ? `RPE ${week.target_rpe}` : null,
  ]
    .filter(Boolean)
    .join(" · ");
}

// A rest final week has no workouts, so it never has a plan.
export function isRestWeek(week: Week, mesocycle: WeekContext): boolean {
  return isFinalWeek(week, mesocycle) && mesocycle.final_week_strategy === "rest";
}

// The server calls a stopped mesocycle "abandoned"; the app's button says
// Stop, so the app calls it Stopped.
const STATUS_LABELS: Record<string, string> = {
  draft: "Draft",
  active: "Active",
  completed: "Completed",
  abandoned: "Stopped",
};

export function statusLabel(status: string): string {
  return STATUS_LABELS[status] ?? status;
}

export function repRangeLabel(min: number, max: number): string {
  return min === max ? `${min}` : `${min}–${max}`;
}

export interface PlannedSet {
  set_type: string;
  tempo: string;
  rep_range_min: number;
  rep_range_max: number;
  target_weight: number | null;
}

// One planned set in a line: "60 kg × 8–10 · straight · normal tempo", or
// "8–12 reps · warm-up · paused tempo" with no weight set. The set type and
// tempo are always named, the everyday straight set at normal tempo too, so
// every line reads the same way (2026-12-09).
export function plannedSetLabel(set: PlannedSet): string {
  const reps = repRangeLabel(set.rep_range_min, set.rep_range_max);
  const load = set.target_weight != null ? `${set.target_weight} kg × ${reps}` : `${reps} reps`;
  const setType = (SET_TYPE_LABELS[set.set_type] ?? set.set_type).toLowerCase();
  const tempo = (TEMPO_LABELS[set.tempo] ?? set.tempo).toLowerCase();
  return `${load} · ${setType} · ${tempo} tempo`;
}

// The server already sends no target RPE for warm-up sets.
export function describeTarget(prescribed: PrescribedSet): string {
  return [
    prescribed.target_weight != null ? `${prescribed.target_weight} kg` : null,
    `${repRangeLabel(prescribed.rep_range_min, prescribed.rep_range_max)} reps`,
    prescribed.target_rpe != null ? `RPE ${prescribed.target_rpe}` : null,
  ]
    .filter(Boolean)
    .join(" · ");
}

export function describePerformed(performed: SetPerformance): string {
  const weight = performed.actual_weight != null ? `${performed.actual_weight} kg × ` : "";
  const rpe = performed.actual_rpe != null ? ` @ RPE ${performed.actual_rpe}` : "";
  return `${weight}${performed.actual_reps ?? "–"}${rpe}`;
}

// A whole exercise-week as groups of identical sets in a row, so repeats
// collapse and a pyramid's steps stay apart: ["20 kg × 10 · warm-up · normal
// tempo", "3 sets of 60 kg × 8–10 · straight · slow tempo"]. Shown one group
// per line (B7; see PlannedSets).
export function plannedSetGroups(sets: PlannedSet[]): string[] {
  const groups: { label: string; count: number }[] = [];
  for (const set of sets) {
    const label = plannedSetLabel(set);
    const last = groups[groups.length - 1];
    if (last && last.label === label) last.count += 1;
    else groups.push({ label, count: 1 });
  }
  return groups.map((g) => (g.count > 1 ? `${g.count} sets of ${g.label}` : g.label));
}

// One tier of a gym's weights: "From 10 kg, every 2 kg". Which weights that
// gives is the server's job; see weightSample.
export function tierLabel(tier: { from_weight: number; step: number }): string {
  return `From ${tier.from_weight} kg, every ${tier.step} kg`;
}

// A tier's first weights as the server listed them, where null marks weights
// left out: "10, 12, 14 …" or "1, 2, 3 … 9".
export function weightSample(sample: (number | null)[]): string {
  return sample.reduce<string>((text, weight, index) => {
    if (weight === null) return `${text} …`;
    if (index === 0) return `${weight}`;
    return sample[index - 1] === null ? `${text} ${weight}` : `${text}, ${weight}`;
  }, "");
}
