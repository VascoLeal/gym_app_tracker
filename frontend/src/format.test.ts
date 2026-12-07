import { describe, expect, it } from "vitest";
import {
  plannedSetLabel,
  positionLabel,
  summarizePlannedSets,
  tierLabel,
  weightSample,
} from "./format";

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

  it("words a gym's tier and the weights the server listed for it", () => {
    expect(tierLabel({ from_weight: 10, step: 2.5 })).toBe("From 10 kg, every 2.5 kg");
    expect(weightSample([10, 12, 14, null])).toBe("10, 12, 14 …");
    expect(weightSample([1, 2, 3, null, 9])).toBe("1, 2, 3 … 9");
    expect(weightSample([1, 3, 5, 7])).toBe("1, 3, 5, 7");
    expect(weightSample([9])).toBe("9");
  });
});
