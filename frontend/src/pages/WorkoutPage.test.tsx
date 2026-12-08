import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { PerformedExercise, PrescribedSet, SetPerformance } from "../api/sessions";
import { WorkoutPage } from "./WorkoutPage";

vi.mock("../auth/AuthContext", () => ({
  useAuth: () => ({ token: "test-token" }),
}));

function prescribedSet(
  id: number,
  setNumber: number,
  overrides: Partial<PrescribedSet> = {}
): PrescribedSet {
  return {
    id,
    set_number: setNumber,
    set_type: "straight_set",
    tempo: "normal",
    rep_range_min: 8,
    rep_range_max: 10,
    target_rpe: 8,
    target_weight: 60,
    ...overrides,
  };
}

type Plan = Pick<PerformedExercise, "plan_source" | "plan_reason">;

// A fake backend holding one session with one exercise. It records every
// logged set, and serves them back on the next GET like the real API.
function serve(
  prescribed: PrescribedSet[],
  plan: Plan = { plan_source: "athlete", plan_reason: null }
) {
  const performed: SetPerformance[] = [];
  const logged: Record<string, unknown>[] = [];

  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === "POST" && url.includes("/performed-exercises/1/sets")) {
        const body = JSON.parse(String(init.body));
        logged.push(body);
        const row = { id: performed.length + 1, set_number: performed.length + 1, ...body };
        performed.push(row);
        return new Response(JSON.stringify(row), { status: 201 });
      }
      return new Response(
        JSON.stringify({
          id: 1, mesocycle_id: 1, week_id: 1, week_number: 2, workout_template_id: 1,
          workout_template_name: "Push A", day_number: 1, training_days_per_week: 3,
          status: "in_progress", started_at: "2026-11-23T10:00:00Z", completed_at: null,
          performed_exercises: [{
            id: 1, template_exercise_id: 1, exercise_id: 1, exercise_name: "Bench Press",
            order_performed: 1, ...plan, prescribed_sets: prescribed, performed_sets: performed,
          }],
        }),
        { status: 200 }
      );
    })
  );
  return logged;
}

function activeSet() {
  const button = screen.getByRole("button", { name: "Log set" });
  return within(button.closest(".set-row") as HTMLElement);
}

function fill(label: string, value: string) {
  fireEvent.change(activeSet().getByLabelText(label), { target: { value } });
}

// Waits for the progress counter, which only changes once the screen has
// reloaded the session from the server after the log.
async function logActiveSet(progressAfter: string) {
  fireEvent.click(screen.getByRole("button", { name: "Log set" }));
  await screen.findByText(progressAfter);
}

describe("WorkoutPage", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("says which training day this is and where it sits in the block (D-4)", async () => {
    serve([prescribedSet(101, 1)]);
    render(<WorkoutPage sessionId={1} onExit={() => {}} />);

    expect(await screen.findByRole("heading", { name: "Push A" })).toBeTruthy();
    expect(screen.getByText("Week 2 · Day 1 of 3")).toBeTruthy();
  });

  it("prefills each set's own target weight, not the previous set's values (A1)", async () => {
    serve([
      prescribedSet(101, 1, { target_weight: 20, rep_range_min: 10, rep_range_max: 10 }),
      prescribedSet(102, 2, { target_weight: 40, rep_range_min: 6, rep_range_max: 6 }),
      prescribedSet(103, 3, { target_weight: 50, rep_range_min: 4, rep_range_max: 4 }),
    ]);
    render(<WorkoutPage sessionId={1} onExit={() => {}} />);
    await screen.findByText("Bench Press");

    for (const [target, typed, progressAfter] of [
      ["20", "21", "1/3 sets"],
      ["40", "41", "2/3 sets"],
    ]) {
      expect(activeSet().getByLabelText("kg")).toHaveProperty("value", target);
      expect(activeSet().getByLabelText("reps")).toHaveProperty("value", "");
      expect(activeSet().getByLabelText("RPE")).toHaveProperty("value", "");
      // Type different values, so anything carried over would show next.
      fill("kg", typed);
      fill("reps", "9");
      fill("RPE", "9");
      await logActiveSet(progressAfter);
    }

    expect(activeSet().getByLabelText("kg")).toHaveProperty("value", "50");
    expect(activeSet().getByLabelText("reps")).toHaveProperty("value", "");
  });

  it("shows targets as placeholders and only allows logging once reps and RPE are entered", async () => {
    serve([prescribedSet(101, 1, { rep_range_min: 8, rep_range_max: 10, target_rpe: 8 })]);
    render(<WorkoutPage sessionId={1} onExit={() => {}} />);
    await screen.findByText("Bench Press");

    expect(activeSet().getByLabelText("reps")).toHaveProperty("placeholder", "8–10");
    expect(activeSet().getByLabelText("RPE")).toHaveProperty("placeholder", "8");
    const logButton = screen.getByRole("button", { name: "Log set" });
    expect(logButton).toHaveProperty("disabled", true);

    fill("reps", "9");
    expect(logButton).toHaveProperty("disabled", true);
    fill("RPE", "8");
    expect(logButton).toHaveProperty("disabled", false);
  });

  it("logs a tapped set against its own prescription, even out of order", async () => {
    const logged = serve([
      prescribedSet(101, 1, { target_weight: 60 }),
      prescribedSet(102, 2, { target_weight: 65 }),
    ]);
    render(<WorkoutPage sessionId={1} onExit={() => {}} />);
    await screen.findByText("Bench Press");

    fireEvent.click(screen.getByRole("button", { name: /Set 2/ }));
    expect(activeSet().getByLabelText("kg")).toHaveProperty("value", "65");
    fill("reps", "8");
    fill("RPE", "8");
    await logActiveSet("1/2 sets");

    expect(logged).toEqual([
      expect.objectContaining({ set_prescription_id: 102, actual_weight: 65, actual_reps: 8 }),
    ]);
    // The untouched set 1 is the one offered next.
    expect(activeSet().getByLabelText("kg")).toHaveProperty("value", "60");
  });

  it("explains the engine's targets behind a tap (E1)", async () => {
    const reason =
      "Increased: you hit the top of the rep range on every working set, at up to RPE 8 (target 8).";
    serve([prescribedSet(101, 1)], { plan_source: "adjusted", plan_reason: reason });
    render(<WorkoutPage sessionId={1} onExit={() => {}} />);
    await screen.findByText("Bench Press");

    // Closed by default, so the sets stay at the top of the card.
    expect(screen.queryByText(reason)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Why these targets?" }));
    expect(screen.getByText(reason)).toBeTruthy();
  });

  it("says when the athlete set this week's targets themselves (E1)", async () => {
    serve([prescribedSet(101, 1)]);
    render(<WorkoutPage sessionId={1} onExit={() => {}} />);
    await screen.findByText("Bench Press");

    fireEvent.click(screen.getByRole("button", { name: "Why these targets?" }));
    expect(screen.getByText(/You set these targets yourself/)).toBeTruthy();
  });

  it("has no explanation to offer when nothing was planned", async () => {
    serve([], { plan_source: null, plan_reason: null });
    render(<WorkoutPage sessionId={1} onExit={() => {}} />);
    await screen.findByText("Bench Press");

    expect(screen.queryByRole("button", { name: "Why these targets?" })).toBeNull();
  });

  it("has no RPE input on a warm-up set and logs it without one", async () => {
    const logged = serve([
      prescribedSet(101, 1, { set_type: "warmup_set", target_weight: 20, target_rpe: null }),
    ]);
    render(<WorkoutPage sessionId={1} onExit={() => {}} />);
    await screen.findByText("Bench Press");

    expect(activeSet().queryByLabelText("RPE")).toBeNull();
    fill("reps", "10");
    await logActiveSet("1/1 sets");

    expect(logged).toEqual([
      expect.objectContaining({ set_prescription_id: 101, actual_reps: 10, actual_rpe: null }),
    ]);
  });
});
