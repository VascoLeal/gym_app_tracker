import { describe, expect, it } from "vitest";
import { plannedSetLabel, positionLabel, summarizePlannedSets } from "./format";

const straight = (weight: number | null, min = 8, max = 10) => ({
  set_type: "straight_set", tempo: "normal", rep_range_min: min, rep_range_max: max,
  target_weight: weight,
});

describe("format", () => {
  it("labels a planned set with or without a weight", () => {
    expect(plannedSetLabel(straight(60))).toBe("60 kg × 8–10");
    expect(plannedSetLabel(straight(null, 8, 12))).toBe("8–12 reps");
    expect(plannedSetLabel({ ...straight(20, 10, 10), set_type: "warmup_set", tempo: "slow" }))
      .toBe("20 kg × 10 warm-up slow tempo");
  });

  it("collapses repeated sets but keeps a pyramid's steps apart", () => {
    expect(summarizePlannedSets([straight(60), straight(60), straight(60)])).toBe("3 sets of 60 kg × 8–10");
    expect(summarizePlannedSets([straight(20), straight(40), straight(40), straight(50)]))
      .toBe("20 kg × 8–10, 2 sets of 40 kg × 8–10, 50 kg × 8–10");
  });

  it("states the position without dates", () => {
    expect(positionLabel(3, 2, 4)).toBe("Week 3 · Day 2 of 4");
  });
});
