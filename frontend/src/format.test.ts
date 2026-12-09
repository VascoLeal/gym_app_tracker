import { describe, expect, it } from "vitest";
import {
  finalWeekLabel,
  plannedSetGroups,
  plannedSetLabel,
  positionLabel,
  tierLabel,
  weeksLabel,
  weekRange,
  weekTitle,
  weightSample,
} from "./format";

const straight = (weight: number | null, min = 8, max = 10) => ({
  set_type: "straight_set", tempo: "normal", rep_range_min: min, rep_range_max: max,
  target_weight: weight,
});

describe("format", () => {
  it("labels a planned set, always naming its set type and tempo", () => {
    // The everyday straight set at normal tempo is named like any other.
    expect(plannedSetLabel(straight(60))).toBe("60 kg × 8–10 · straight · normal tempo");
    expect(plannedSetLabel(straight(null, 8, 12))).toBe("8–12 reps · straight · normal tempo");
    expect(plannedSetLabel({ ...straight(70), tempo: "slow" })).toBe(
      "70 kg × 8–10 · straight · slow tempo"
    );
    expect(plannedSetLabel({ ...straight(24, 8, 12), set_type: "drop_set" })).toBe(
      "24 kg × 8–12 · drop set · normal tempo"
    );
    expect(plannedSetLabel({ ...straight(20, 10, 10), set_type: "warmup_set", tempo: "paused" }))
      .toBe("20 kg × 10 · warm-up · paused tempo");
  });

  it("groups repeated sets but keeps a pyramid's steps apart (B7)", () => {
    const sn = " · straight · normal tempo";
    expect(plannedSetGroups([straight(60), straight(60), straight(60)])).toEqual([
      `3 sets of 60 kg × 8–10${sn}`,
    ]);
    expect(plannedSetGroups([straight(20), straight(40), straight(40), straight(50)])).toEqual([
      `20 kg × 8–10${sn}`,
      `2 sets of 40 kg × 8–10${sn}`,
      `50 kg × 8–10${sn}`,
    ]);
    // Only sets in a row group: the same set again later is its own line.
    expect(plannedSetGroups([straight(40), straight(50), straight(40)])).toEqual([
      `40 kg × 8–10${sn}`,
      `50 kg × 8–10${sn}`,
      `40 kg × 8–10${sn}`,
    ]);
    // A different tempo is a different group.
    expect(plannedSetGroups([straight(40), { ...straight(40), tempo: "slow" }])).toEqual([
      `40 kg × 8–10${sn}`,
      "40 kg × 8–10 · straight · slow tempo",
    ]);
  });

  it("names the final weeks one way everywhere, without '(deload)' (B6)", () => {
    expect(["normal", "reduced_load", "rest", "strength_test"].map(finalWeekLabel)).toEqual([
      "Normal",
      "Reduced load",
      "Rest",
      "Strength test",
    ]);
    const week4 = { id: 4, week_number: 4, is_deload: false, target_rpe: 10 };
    expect(weekTitle(week4, { number_of_weeks: 4, final_week_strategy: "strength_test" })).toBe(
      "Week 4 · Strength test · RPE 10"
    );
    // A normal final week is just another week.
    expect(weekTitle(week4, { number_of_weeks: 4, final_week_strategy: "normal" })).toBe("Week 4 · RPE 10");
    expect(
      weekTitle({ ...week4, target_rpe: null }, { number_of_weeks: 4, final_week_strategy: "rest" })
    ).toBe("Week 4 · Rest");
    expect(weekTitle(week4, { number_of_weeks: 5, final_week_strategy: "rest" })).toBe("Week 4 · RPE 10");
  });

  it("counts weeks", () => {
    expect(weeksLabel(1)).toBe("1 week");
    expect(weeksLabel(52)).toBe("52 weeks");
  });

  it("names a run of weeks, which can be a single week", () => {
    expect(weekRange(2, 2)).toBe("week 2");
    expect(weekRange(2, 8)).toBe("weeks 2–8");
  });

  it("states the position without dates", () => {
    expect(positionLabel(3, 2, 4)).toBe("Week 3 · Day 2 of 4");
  });

  it("words a gym's tier and the weights the server listed for it", () => {
    expect(tierLabel({ from_weight: 10, step: 2.5 })).toBe("From 10 kg, every 2.5 kg");
    expect(weightSample([10, 12, 14, null])).toBe("10, 12, 14 …");
    expect(weightSample([1, 2, 3, null, 9])).toBe("1, 2, 3 … 9");
    expect(weightSample([1, 3, 5, 7])).toBe("1, 3, 5, 7");
    expect(weightSample([9])).toBe("9");
  });
});
