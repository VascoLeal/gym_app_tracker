import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ExercisePrescription, Mesocycle, SetPrescription } from "../api/mesocycles";
import { PrescriptionsSection } from "./PrescriptionsSection";

const WEEKS = [
  { id: 1, week_number: 1, is_deload: false, target_rpe: 7 },
  { id: 2, week_number: 2, is_deload: false, target_rpe: 9 },
  { id: 3, week_number: 3, is_deload: false, target_rpe: 10 },
];

const MESOCYCLE: Mesocycle = {
  id: 7, athlete_id: 1, name: "Block 1", number_of_weeks: 3, final_week_strategy: "normal",
  status: "draft", sessions_completed: 0, current_week_number: 1, current_day_number: 1,
  training_days_per_week: 1, next_workout_template_id: 3, in_progress_session_id: null,
  weeks: WEEKS,
  workout_templates: [{
    id: 3, name: "Push", order_in_split: 1,
    exercises: [{ id: 100, exercise_id: 10, exercise_name: "Bench", order_in_workout: 1 }],
  }],
};

const PROJECTED = "Projected: about 5% a week, in weights your gym has.";

interface SetBody {
  id?: number;
  set_type: string;
  tempo: string;
  rep_range_min: number;
  rep_range_max: number;
  target_weight: number | null;
}

// The backend for these tests, with a stand-in for the engine: each week it
// owns is the week before plus 5 kg a set. Saving a week makes it the
// athlete's; Reset to auto hands it back.
function serve(options: { week1?: number[]; refuseSaves?: string } = {}) {
  const plans = new Map<number, ExercisePrescription>();
  const writes: { method: string; url: string; body: unknown }[] = [];
  let nextSetId = 1000;

  function store(weekId: number, source: ExercisePrescription["source"], sets: SetBody[]) {
    const stored: SetPrescription[] = sets.map((s, i) => ({
      id: s.id ?? nextSetId++, set_number: i + 1, set_type: s.set_type, tempo: s.tempo,
      rep_range_min: s.rep_range_min, rep_range_max: s.rep_range_max,
      target_rpe: WEEKS[weekId - 1].target_rpe, target_weight: s.target_weight,
    }));
    plans.set(weekId, {
      id: 500 + weekId, template_exercise_id: 100, week_id: weekId, notes: "", source,
      reason: source === "athlete" ? null : PROJECTED, trained: false, sets: stored,
    });
  }

  function runEngine() {
    for (const week of WEEKS.slice(1)) {
      const previous = plans.get(week.id - 1);
      const current = plans.get(week.id);
      if (!previous || current?.source === "athlete") continue;
      store(week.id, "projected", previous.sets.map((s, i) => ({
        ...s, id: current?.sets[i]?.id,
        target_weight: s.target_weight === null ? null : s.target_weight + 5,
      })));
    }
  }

  if (options.week1) {
    store(1, "athlete", options.week1.map((w) => ({
      set_type: "straight_set", tempo: "normal", rep_range_min: 8, rep_range_max: 10, target_weight: w,
    })));
    runEngine();
  }

  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      const body = init?.body ? JSON.parse(String(init.body)) : null;
      const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status });
      if (method !== "GET") writes.push({ method, url, body });

      if (method === "POST" && url.endsWith("/template-exercises/100/prescriptions")) {
        store(body.week_id, "athlete", body.sets);
        runEngine();
        return json(plans.get(body.week_id), 201);
      }
      const saved = url.match(/\/exercise-prescriptions\/5(\d+)\/sets$/);
      if (method === "PUT" && saved) {
        if (options.refuseSaves) return json({ detail: options.refuseSaves }, 422);
        store(Number(saved[1]), "athlete", body.sets);
        runEngine();
        return json(plans.get(Number(saved[1])));
      }
      const reset = url.match(/\/exercise-prescriptions\/5(\d+)\/reset$/);
      if (method === "POST" && reset) {
        const plan = plans.get(Number(reset[1]))!;
        plans.set(plan.week_id, { ...plan, source: "projected" });
        runEngine();
        return json(plans.get(plan.week_id));
      }
      const week = url.match(/\/weeks\/(\d+)\/prescriptions$/);
      if (week) {
        const found = plans.get(Number(week[1]));
        return json(found ? [found] : []);
      }
      return json({ detail: "Not found." }, 404);
    })
  );
  return writes;
}

// One week's row: its heading, badge, sets and buttons.
function week(n: number) {
  return within(screen.getByText(new RegExp(`^Week ${n} · `)).closest("li") as HTMLElement);
}

function kg(setNumber: number) {
  return within(screen.getByRole("group", { name: `Set ${setNumber}` })).getByLabelText("kg");
}

describe("PrescriptionsSection", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("names the later weeks right in 2-week and 1-week blocks (B5)", async () => {
    serve();
    const twoWeeks = {
      ...MESOCYCLE, number_of_weeks: 2, weeks: [WEEKS[0], { ...WEEKS[1], target_rpe: 10 }],
    };
    render(<PrescriptionsSection mesocycle={twoWeeks} token="test-token" />);
    await screen.findByText("Week 1 · RPE 7");
    expect(screen.getByText(/The engine previews the rest of the mesocycle from it/)).toBeTruthy();
    expect(screen.getByText("Week 2 is filled in once week 1 is planned.")).toBeTruthy();
    fireEvent.click(week(1).getByRole("button", { name: "Plan week 1" }));
    expect(screen.getByText("The engine builds week 2 from week 1.")).toBeTruthy();
    cleanup();

    const oneWeek = { ...MESOCYCLE, number_of_weeks: 1, weeks: [WEEKS[0]] };
    render(<PrescriptionsSection mesocycle={oneWeek} token="test-token" />);
    await screen.findByText("Week 1 · RPE 7");
    expect(screen.getByText(/It's this mesocycle's only week/)).toBeTruthy();
    expect(screen.queryByText(/weeks? 2/)).toBeNull();
    fireEvent.click(week(1).getByRole("button", { name: "Plan week 1" }));
    // The editor is open, with no hint about weeks that don't exist.
    expect(screen.getByRole("button", { name: "Save" })).toBeTruthy();
    expect(document.querySelector(".plan-hint")).toBeNull();
  });

  it("asks for week 1, then shows the engine's preview of the later weeks (C3)", async () => {
    const writes = serve();
    render(<PrescriptionsSection mesocycle={MESOCYCLE} token="test-token" />);

    await screen.findByText("Week 1 · RPE 7");
    expect(week(1).getByText("Not planned yet")).toBeTruthy();
    // Nothing to show for the later weeks yet, and nothing to plan in them.
    expect(screen.getByText("Weeks 2–3 are filled in once week 1 is planned.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Show weeks/ })).toBeNull();

    fireEvent.click(week(1).getByRole("button", { name: "Plan week 1" }));
    expect(screen.getByText("The engine builds weeks 2–3 from week 1.")).toBeTruthy();
    fireEvent.change(kg(1), { target: { value: "100" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await vi.waitFor(() => expect(week(1).getByText("100 kg × 8–12 · straight · normal tempo")).toBeTruthy());
    expect(week(1).getByText("Yours")).toBeTruthy();
    expect(writes).toEqual([{
      method: "POST",
      url: expect.stringContaining("/template-exercises/100/prescriptions"),
      body: {
        week_id: 1,
        sets: [{ set_type: "straight_set", tempo: "normal", rep_range_min: 8, rep_range_max: 12, target_weight: 100 }],
      },
    }]);

    // Without a reload: the screen fetched every week after the saved one.
    fireEvent.click(screen.getByRole("button", { name: "Show weeks 2–3" }));
    expect(week(2).getByText("105 kg × 8–12 · straight · normal tempo")).toBeTruthy();
    expect(week(2).getByText("Preview")).toBeTruthy();
    expect(week(3).getByText("110 kg × 8–12 · straight · normal tempo")).toBeTruthy();
  });

  it("explains a preview week behind Why?", async () => {
    serve({ week1: [100] });
    render(<PrescriptionsSection mesocycle={MESOCYCLE} token="test-token" />);
    fireEvent.click(await screen.findByRole("button", { name: "Show weeks 2–3" }));

    expect(screen.queryByText(PROJECTED)).toBeNull();
    fireEvent.click(week(2).getByRole("button", { name: "Why?" }));
    expect(week(2).getByText(PROJECTED)).toBeTruthy();
  });

  it("makes a changed preview week yours, and Reset to auto hands it back (C3, D-2)", async () => {
    const writes = serve({ week1: [100, 100] });
    render(<PrescriptionsSection mesocycle={MESOCYCLE} token="test-token" />);
    fireEvent.click(await screen.findByRole("button", { name: "Show weeks 2–3" }));
    expect(week(2).getByText("2 sets of 105 kg × 8–10 · straight · normal tempo")).toBeTruthy();
    expect(week(2).queryByRole("button", { name: "Reset to auto" })).toBeNull();

    fireEvent.click(week(2).getByRole("button", { name: "Change" }));
    expect(screen.getByText(/Saving makes week 2 yours/)).toBeTruthy();
    fireEvent.change(kg(2), { target: { value: "102,5" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await vi.waitFor(() => expect(week(2).getByText("Yours")).toBeTruthy());
    // One request with both sets, in order, each with its id so it's updated in place.
    expect(writes).toHaveLength(1);
    expect(writes[0]).toEqual({
      method: "PUT",
      url: expect.stringContaining("/exercise-prescriptions/502/sets"),
      body: {
        sets: [
          { id: expect.any(Number), set_type: "straight_set", tempo: "normal", rep_range_min: 8, rep_range_max: 10, target_weight: 105 },
          { id: expect.any(Number), set_type: "straight_set", tempo: "normal", rep_range_min: 8, rep_range_max: 10, target_weight: 102.5 },
        ],
      },
    });
    // Mixed sets read as a list, one line each (B7).
    expect(week(2).getByText("105 kg × 8–10 · straight · normal tempo")).toBeTruthy();
    expect(week(2).getByText("102.5 kg × 8–10 · straight · normal tempo")).toBeTruthy();
    // The engine rebuilt week 3 from the athlete's week 2.
    expect(week(3).getByText("110 kg × 8–10 · straight · normal tempo")).toBeTruthy();
    expect(week(3).getByText("107.5 kg × 8–10 · straight · normal tempo")).toBeTruthy();

    fireEvent.click(week(2).getByRole("button", { name: "Reset to auto" }));
    const dialog = screen.getByRole("alertdialog");
    expect(dialog.textContent).toContain("Hand week 2 back to the engine?");
    expect(writes).toHaveLength(1);
    fireEvent.click(within(dialog).getByRole("button", { name: "Reset to auto" }));

    await vi.waitFor(() => expect(week(2).getByText("Preview")).toBeTruthy());
    expect(writes[1]).toEqual({
      method: "POST", url: expect.stringContaining("/exercise-prescriptions/502/reset"), body: null,
    });
    expect(week(2).getByText("2 sets of 105 kg × 8–10 · straight · normal tempo")).toBeTruthy();
  });

  it("shows why the server refused a save, and keeps the changes open", async () => {
    serve({ week1: [100], refuseSaves: "Set 1: A rep range's lower number can't be above its upper one." });
    render(<PrescriptionsSection mesocycle={MESOCYCLE} token="test-token" />);
    await screen.findByText("Week 1 · RPE 7");

    fireEvent.click(week(1).getByRole("button", { name: "Edit" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    expect(
      await screen.findByText("Set 1: A rep range's lower number can't be above its upper one.")
    ).toBeTruthy();
    expect(screen.getByRole("button", { name: "Save" })).toBeTruthy();
  });

  it("keeps one week open for editing at a time", async () => {
    serve({ week1: [100] });
    render(<PrescriptionsSection mesocycle={MESOCYCLE} token="test-token" />);
    fireEvent.click(await screen.findByRole("button", { name: "Show weeks 2–3" }));

    fireEvent.click(week(1).getByRole("button", { name: "Edit" }));

    // Opening another week would lose the unsaved changes.
    expect(week(2).queryByRole("button", { name: "Change" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(week(2).getByRole("button", { name: "Change" })).toBeTruthy();
  });

  it("no longer offers to copy week 1 into the other weeks", async () => {
    serve({ week1: [100] });
    render(<PrescriptionsSection mesocycle={MESOCYCLE} token="test-token" />);
    fireEvent.click(await screen.findByRole("button", { name: "Show weeks 2–3" }));

    // A copy would make those weeks the athlete's, which switches the engine off for them.
    expect(screen.queryByRole("button", { name: /copy/i })).toBeNull();
  });
});
