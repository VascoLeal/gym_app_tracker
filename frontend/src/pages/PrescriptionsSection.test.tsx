import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ExercisePrescription, Mesocycle } from "../api/mesocycles";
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

function prescription(weekId: number, source: ExercisePrescription["source"]): ExercisePrescription {
  return {
    id: 500 + weekId, template_exercise_id: 100, week_id: weekId, notes: "", source,
    reason: source === "athlete" ? null : "Projected: about 5% a week, in weights your gym has.",
    sets: [{
      id: 900 + weekId, set_number: 1, set_type: "straight_set", tempo: "normal",
      rep_range_min: 8, rep_range_max: 12, target_rpe: 7, target_weight: null,
    }],
  };
}

// The backend for these tests. Like the real one, saving a week makes it the
// athlete's, and the progression engine then fills every week after it.
function serve() {
  const planned = new Map<number, ExercisePrescription>();
  const writes: { method: string; url: string; body: unknown }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === "POST" && url.endsWith("/template-exercises/100/prescriptions")) {
        const body = JSON.parse(String(init.body));
        writes.push({ method: "POST", url, body });
        for (const week of WEEKS) {
          if (week.id === body.week_id) planned.set(week.id, prescription(week.id, "athlete"));
          else if (week.id > body.week_id) planned.set(week.id, prescription(week.id, "projected"));
        }
        return new Response(JSON.stringify(planned.get(body.week_id)), { status: 201 });
      }
      const week = url.match(/\/weeks\/(\d+)\/prescriptions$/);
      if (week) {
        const found = planned.get(Number(week[1]));
        return new Response(JSON.stringify(found ? [found] : []), { status: 200 });
      }
      return new Response(JSON.stringify({ detail: "Not found." }), { status: 404 });
    })
  );
  return writes;
}

// A week's row in Bench's table: "Week 2 · target RPE 9 | 1 set · 8-12 reps Edit".
function row(weekNumber: number): HTMLElement {
  return screen.getByText(new RegExp(`^Week ${weekNumber} `)).closest("tr") as HTMLElement;
}

describe("PrescriptionsSection", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("shows the weeks the engine fills as soon as week 1 is saved", async () => {
    const writes = serve();
    render(<PrescriptionsSection mesocycle={MESOCYCLE} token="test-token" />);

    await screen.findByText(/^Week 1 /);
    expect(row(2).textContent).toContain("Not planned yet");
    fireEvent.click(within(row(1)).getByRole("button", { name: "Plan" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    // Without a reload: the screen fetches every week after the saved one.
    await vi.waitFor(() => expect(within(row(3)).getByRole("button", { name: "Edit" })).toBeTruthy());
    for (const week of [1, 2, 3]) {
      expect(row(week).textContent).toContain("1 set · 8-12 reps");
    }
    expect(writes).toEqual([
      {
        method: "POST",
        url: expect.stringContaining("/template-exercises/100/prescriptions"),
        body: {
          week_id: 1,
          sets: [{ set_type: "straight_set", tempo: "normal", rep_range_min: 8, rep_range_max: 12, target_weight: null }],
        },
      },
    ]);
  });

  it("no longer offers to copy week 1 into the other weeks", async () => {
    serve();
    render(<PrescriptionsSection mesocycle={MESOCYCLE} token="test-token" />);

    await screen.findByText(/^Week 1 /);
    fireEvent.click(within(row(1)).getByRole("button", { name: "Plan" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await vi.waitFor(() => expect(within(row(1)).getByRole("button", { name: "Edit" })).toBeTruthy());

    // A copy would make those weeks the athlete's, which switches the engine off for them.
    expect(screen.queryByRole("button", { name: /copy/i })).toBeNull();
  });
});
