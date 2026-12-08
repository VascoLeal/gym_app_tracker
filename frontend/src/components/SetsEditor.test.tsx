import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it } from "vitest";
import type { SetPrescription } from "../api/mesocycles";
import { draftFrom, readDraftSets, type DraftSet } from "./draftSets";
import { SetsEditor } from "./SetsEditor";

function saved(id: number, setType: string, min: number, max: number, weight: number | null): SetPrescription {
  return {
    id, set_number: id, set_type: setType, tempo: "normal", rep_range_min: min,
    rep_range_max: max, target_rpe: 8, target_weight: weight,
  };
}

// Holds the sets the way a planning screen does. `latest` is what the editor
// last handed back.
let latest: DraftSet[] = [];
function Editor({ initial }: { initial: SetPrescription[] }) {
  const [sets, setSets] = useState(() => initial.map(draftFrom));
  return (
    <SetsEditor
      sets={sets}
      onChange={(next) => {
        latest = next;
        setSets(next);
      }}
    />
  );
}

function set(n: number) {
  return within(screen.getByRole("group", { name: `Set ${n}` }));
}

function values(n: number) {
  const fields = set(n);
  return {
    type: (fields.getByLabelText("Set type") as HTMLSelectElement).value,
    min: (fields.getByLabelText("Min reps") as HTMLInputElement).value,
    max: (fields.getByLabelText("Max reps") as HTMLInputElement).value,
    kg: (fields.getByLabelText("kg") as HTMLInputElement).value,
  };
}

function saveable() {
  const read = readDraftSets(latest);
  if ("problem" in read) throw new Error(read.problem);
  return read.sets;
}

describe("SetsEditor", () => {
  afterEach(cleanup);

  it("starts a new set as a copy of the last one (C4)", () => {
    render(<Editor initial={[saved(1, "straight_set", 6, 8, 100)]} />);

    fireEvent.click(screen.getByRole("button", { name: "Add set" }));

    expect(values(2)).toEqual({ type: "straight_set", min: "6", max: "8", kg: "100" });
    // A copy is a new set: only the original keeps its id.
    expect(saveable().map((s) => s.id)).toEqual([1, undefined]);
  });

  it("puts a duplicate right after the set it copies (C4)", () => {
    render(
      <Editor initial={[saved(1, "warmup_set", 5, 5, 60), saved(2, "straight_set", 8, 10, 100)]} />
    );

    fireEvent.click(set(1).getByRole("button", { name: "Duplicate" }));

    expect([values(1).type, values(2).type, values(3).type]).toEqual([
      "warmup_set",
      "warmup_set",
      "straight_set",
    ]);
    expect(saveable().map((s) => s.id)).toEqual([1, undefined, 2]);
  });

  it("labels the set type and tempo boxes, and names each tempo plainly (B4)", () => {
    render(<Editor initial={[saved(1, "warmup_set", 5, 5, 60)]} />);

    const setType = set(1).getByLabelText("Set type") as HTMLSelectElement;
    const tempo = set(1).getByLabelText("Tempo") as HTMLSelectElement;
    expect(setType.value).toBe("warmup_set");
    expect(Array.from(tempo.options, (o) => [o.value, o.textContent])).toEqual([
      ["normal", "Normal"],
      ["slow", "Slow"],
      ["explosive", "Explosive"],
      ["paused", "Paused"],
    ]);

    fireEvent.change(tempo, { target: { value: "paused" } });
    expect(saveable()[0].tempo).toBe("paused");
  });

  it("changes sets one at a time, with no row for every set at once (B3)", () => {
    render(
      <Editor
        initial={[saved(1, "straight_set", 6, 8, 80), saved(2, "straight_set", 8, 10, 90)]}
      />
    );

    expect(screen.queryByText(/All sets at once/)).toBeNull();
    expect(screen.getAllByRole("group").map((g) => g.getAttribute("aria-label"))).toEqual([
      "Set 1",
      "Set 2",
    ]);
    fireEvent.change(set(2).getByLabelText("Set type"), { target: { value: "drop_set" } });
    expect([values(1).type, values(2).type]).toEqual(["straight_set", "drop_set"]);
  });

  it("only offers Remove when there's more than one set", () => {
    render(<Editor initial={[saved(1, "straight_set", 8, 10, 100)]} />);

    expect((set(1).getByRole("button", { name: "Remove" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("readDraftSets", () => {
  const draft = (patch: Partial<DraftSet>): DraftSet => ({
    key: "k", set_type: "straight_set", tempo: "normal", reps_min: "8", reps_max: "10",
    weight: "", ...patch,
  });

  it("takes a comma as the decimal mark, and a blank weight as none", () => {
    expect(readDraftSets([draft({ weight: "11,25" }), draft({ weight: " " })])).toEqual({
      sets: [
        { set_type: "straight_set", tempo: "normal", rep_range_min: 8, rep_range_max: 10, target_weight: 11.25 },
        { set_type: "straight_set", tempo: "normal", rep_range_min: 8, rep_range_max: 10, target_weight: null },
      ],
    });
  });

  it("says which set to fix when a box doesn't hold a number", () => {
    expect(readDraftSets([draft({}), draft({ reps_min: "8.5" })])).toEqual({
      problem: "Set 2: reps must be whole numbers.",
    });
    expect(readDraftSets([draft({ weight: "abc" })])).toEqual({
      problem: "Set 1: the weight isn't a number.",
    });
  });
});
