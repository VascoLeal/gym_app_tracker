import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MesocycleViewerPage } from "./MesocycleViewerPage";

vi.mock("../auth/AuthContext", () => ({
  useAuth: () => ({ token: "test-token" }),
}));

const MESOCYCLE = {
  id: 5, athlete_id: 1, name: "Spring Block", number_of_weeks: 3, final_week_strategy: "reduced_load",
  status: "active", sessions_completed: 1, current_week_number: 1, current_day_number: 2,
  training_days_per_week: 2, next_workout_template_id: 12, in_progress_session_id: 31,
  weeks: [
    { id: 101, week_number: 1, is_deload: false, target_rpe: 7 },
    { id: 102, week_number: 2, is_deload: false, target_rpe: 10 },
    { id: 103, week_number: 3, is_deload: true, target_rpe: null },
  ],
  workout_templates: [
    { id: 11, name: "Push", order_in_split: 1, exercises: [
      { id: 21, exercise_id: 1, exercise_name: "Bench Press", order_in_workout: 1 },
    ] },
    { id: 12, name: "Pull", order_in_split: 2, exercises: [
      { id: 22, exercise_id: 2, exercise_name: "Lat Pulldown", order_in_workout: 1 },
    ] },
  ],
};

function set(id: number, weight: number, setType = "straight_set") {
  return {
    id, set_number: id % 10, set_type: setType, tempo: "normal", rep_range_min: 8,
    rep_range_max: 10, target_rpe: setType === "warmup_set" ? null : 7, target_weight: weight,
  };
}

// Bench is planned for weeks 1 and 2, and its week 1 workout (Push) is done;
// Lat Pulldown isn't planned at all.
const WEEK_1_PLANS = [{
  id: 41, template_exercise_id: 21, week_id: 101, notes: "", source: "athlete", reason: null,
  trained: true, sets: [set(51, 20, "warmup_set"), set(52, 60), set(53, 60)],
}];

const INCREASED = "Increased: you hit the top of the rep range on every working set, at up to RPE 8 (target 7).";
const WEEK_2_PLANS = [{
  id: 42, template_exercise_id: 21, week_id: 102, notes: "", source: "adjusted", reason: INCREASED,
  trained: false, sets: [set(54, 20, "warmup_set"), set(55, 65), set(56, 65)],
}];

const SESSIONS = [
  { id: 30, week_number: 1, day_number: 1, training_days_per_week: 2, workout_template_name: "Push",
    status: "completed", sets_logged: 2 },
  { id: 31, week_number: 1, day_number: 2, training_days_per_week: 2, workout_template_name: "Pull",
    status: "in_progress", sets_logged: 0 },
];

const SESSION_30 = {
  id: 30, mesocycle_id: 5, week_id: 101, week_number: 1, workout_template_id: 11,
  workout_template_name: "Push", day_number: 1, training_days_per_week: 2, status: "completed",
  started_at: "2026-12-01T10:00:00Z", completed_at: "2026-12-01T11:00:00Z",
  performed_exercises: [{
    id: 61, template_exercise_id: 21, exercise_id: 1, exercise_name: "Bench Press",
    order_performed: 1, prescribed_sets: WEEK_1_PLANS[0].sets,
    performed_sets: [
      { id: 71, set_prescription_id: 52, set_number: 1, actual_weight: 60, actual_reps: 9,
        actual_rpe: 8, notes: null },
    ],
  }],
};

function serve(mesocycleOverrides: Record<string, unknown> = {}) {
  const writes: { method: string; url: string; body: unknown }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method && init.method !== "GET") {
        writes.push({ method: init.method, url, body: init.body ? JSON.parse(String(init.body)) : null });
        return new Response(null, { status: 204 });
      }
      const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200 });
      if (url.endsWith("/mesocycles/5")) return json({ ...MESOCYCLE, ...mesocycleOverrides });
      if (url.endsWith("/mesocycles/5/sessions")) return json(SESSIONS);
      if (url.endsWith("/weeks/101/prescriptions")) return json(WEEK_1_PLANS);
      if (url.endsWith("/weeks/102/prescriptions")) return json(WEEK_2_PLANS);
      if (url.includes("/weeks/")) return json([]);
      if (url.endsWith("/workout-sessions/30")) return json(SESSION_30);
      return new Response("{}", { status: 404 });
    })
  );
  return writes;
}

describe("MesocycleViewerPage", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("shows where you are and each exercise's plan, week by week", async () => {
    serve();
    render(<MesocycleViewerPage mesocycleId={5} onDone={() => {}} />);

    expect(await screen.findByText("Week 1 · Day 2 of 2")).toBeTruthy();
    expect(screen.getByText(/Final week: Reduced load \(deload\)/)).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Day 1 · Push" })).toBeTruthy();
    // Closed, an exercise shows the current week's plan, repeated sets collapsed.
    expect(screen.getByText("Week 1: 20 kg × 8–10 warm-up, 2 sets of 60 kg × 8–10")).toBeTruthy();
    expect(screen.getByText("Week 1: Not planned yet")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Bench Press/ }));
    expect(screen.getByText("Week 2 · RPE 10")).toBeTruthy();
    // The final week is named by what it does.
    expect(screen.getByText("Week 3 · Reduced load")).toBeTruthy();
  });

  it("lets the active mesocycle's coming weeks be changed, but not trained ones (D-2)", async () => {
    const writes = serve();
    render(<MesocycleViewerPage mesocycleId={5} onDone={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: /Bench Press/ }));

    const week1 = within(screen.getByText("Week 1 · RPE 7").closest("li") as HTMLElement);
    expect(week1.getByText("Done")).toBeTruthy();
    expect(week1.queryByRole("button", { name: /^(Edit|Change)$/ })).toBeNull();

    const week2 = within(screen.getByText("Week 2 · RPE 10").closest("li") as HTMLElement);
    expect(week2.getByText("Adjusted")).toBeTruthy();
    fireEvent.click(week2.getByRole("button", { name: "Why?" }));
    expect(week2.getByText(INCREASED)).toBeTruthy();

    fireEvent.click(week2.getByRole("button", { name: "Change" }));
    fireEvent.change(within(screen.getByRole("group", { name: "Set 3" })).getByLabelText("kg"), {
      target: { value: "62,5" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await vi.waitFor(() => expect(screen.queryByRole("button", { name: "Save" })).toBeNull());
    const planned = { tempo: "normal", rep_range_min: 8, rep_range_max: 10 };
    expect(writes).toEqual([{
      method: "PUT",
      url: expect.stringContaining("/exercise-prescriptions/42/sets"),
      body: {
        sets: [
          { id: 54, set_type: "warmup_set", ...planned, target_weight: 20 },
          { id: 55, set_type: "straight_set", ...planned, target_weight: 65 },
          { id: 56, set_type: "straight_set", ...planned, target_weight: 62.5 },
        ],
      },
    }]);
  });

  it("shows a finished mesocycle's plan with nothing to change", async () => {
    serve({ status: "completed", in_progress_session_id: null });
    render(<MesocycleViewerPage mesocycleId={5} onDone={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: /Bench Press/ }));

    expect(screen.getByText("Week 2 · RPE 10")).toBeTruthy();
    expect(
      screen.queryByRole("button", { name: /^(Edit|Change|Reset to auto|Plan week 1)$/ })
    ).toBeNull();
  });

  it("lists workouts newest first and opens one to compare target and done", async () => {
    serve();
    render(<MesocycleViewerPage mesocycleId={5} onDone={() => {}} />);

    const rows = await screen.findAllByRole("button", { name: /Week 1 · Day \d of 2/ });
    expect(rows.map((r) => r.textContent)).toEqual([
      expect.stringContaining("Pull"),
      expect.stringContaining("Push"),
    ]);

    fireEvent.click(rows[1]);
    expect(await screen.findByText("Done: 60 kg × 9 @ RPE 8")).toBeTruthy();
    expect(screen.getByText("Set 2 · target 60 kg · 8–10 reps · RPE 7")).toBeTruthy();
    expect(screen.getAllByText("Not logged")).toHaveLength(2);
  });

  it("stops the mesocycle only after confirming, keeping it as history (D-3)", async () => {
    const writes = serve();
    const onDone = vi.fn();
    render(<MesocycleViewerPage mesocycleId={5} onDone={onDone} />);

    fireEvent.click(await screen.findByRole("button", { name: "Stop mesocycle" }));
    const dialog = screen.getByRole("alertdialog");
    expect(dialog.textContent).toContain("The workout in progress is closed too.");
    expect(writes).toEqual([]);

    fireEvent.click(within(dialog).getByRole("button", { name: "Stop mesocycle" }));
    await vi.waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(writes).toEqual([
      { method: "POST", url: expect.stringContaining("/mesocycles/5/stop"), body: { keep_as_history: true } },
    ]);
  });

  it("deletes the mesocycle with its workouts after confirming (D-3)", async () => {
    const writes = serve();
    render(<MesocycleViewerPage mesocycleId={5} onDone={() => {}} />);

    fireEvent.click(await screen.findByRole("button", { name: "Delete mesocycle" }));
    const dialog = screen.getByRole("alertdialog");
    expect(dialog.textContent).toContain("every workout logged in it are erased");
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete permanently" }));

    await vi.waitFor(() =>
      expect(writes).toEqual([
        { method: "POST", url: expect.stringContaining("/mesocycles/5/stop"), body: { keep_as_history: false } },
      ])
    );
  });

  it("shows a stopped mesocycle read-only, and Delete removes it for good", async () => {
    const writes = serve({ status: "abandoned", in_progress_session_id: null });
    const onDone = vi.fn();
    render(<MesocycleViewerPage mesocycleId={5} onDone={onDone} />);

    expect(await screen.findByText(/Final week: Reduced load \(deload\) · Stopped/)).toBeTruthy();
    // No "where you are" or "this week" once it's over, and nothing to stop.
    expect(screen.queryByText("Week 1 · Day 2 of 2")).toBeNull();
    expect(screen.queryByText(/^Week 1: /)).toBeNull();
    expect(screen.queryByRole("button", { name: "Stop mesocycle" })).toBeNull();
    // Its plan and workouts are still there to look back on.
    fireEvent.click(screen.getByRole("button", { name: /Bench Press/ }));
    expect(screen.getByText("Week 1 · RPE 7")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: /Week 1 · Day \d of 2/ })).toHaveLength(2);

    fireEvent.click(screen.getByRole("button", { name: "Delete mesocycle" }));
    fireEvent.click(screen.getByRole("button", { name: "Delete permanently" }));
    await vi.waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(writes).toEqual([
      { method: "DELETE", url: expect.stringContaining("/mesocycles/5"), body: null },
    ]);
  });
});
