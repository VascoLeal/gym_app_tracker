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

function loggedSet(
  id: number,
  setPrescriptionId: number | null,
  overrides: Partial<SetPerformance> = {}
): SetPerformance {
  return {
    id,
    set_prescription_id: setPrescriptionId,
    set_number: id,
    actual_weight: 60,
    actual_reps: 9,
    actual_rpe: 8,
    notes: null,
    ...overrides,
  };
}

type Plan = Pick<PerformedExercise, "plan_source" | "plan_reason">;

interface FakeExercise {
  name: string;
  prescribed: PrescribedSet[];
  performed?: SetPerformance[];
  plan?: Plan;
}

interface Write {
  method: string;
  url: string;
  body: Record<string, unknown> | null;
}

// A fake backend holding one in-progress session. It logs, corrects and
// removes sets like the real API, serves them back on the next GET, and
// records every write. Exercise ids are 1, 2 … in the order given.
function serveExercises(exercises: FakeExercise[]): Write[] {
  const writes: Write[] = [];
  const state = exercises.map((e, i) => ({ ...e, id: i + 1, performed: [...(e.performed ?? [])] }));
  let nextId = 500;

  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      const body = init?.body ? JSON.parse(String(init.body)) : null;
      if (method !== "GET") writes.push({ method, url, body });

      const logInto = url.match(/\/performed-exercises\/(\d+)\/sets$/);
      if (method === "POST" && logInto) {
        const exercise = state.find((e) => e.id === Number(logInto[1]))!;
        const row = { id: nextId, set_number: nextId, notes: null, ...body };
        nextId += 1;
        exercise.performed.push(row);
        return new Response(JSON.stringify(row), { status: 201 });
      }
      const loggedSetUrl = url.match(/\/set-performances\/(\d+)$/);
      if (loggedSetUrl) {
        const id = Number(loggedSetUrl[1]);
        const exercise = state.find((e) => e.performed.some((s) => s.id === id))!;
        const index = exercise.performed.findIndex((s) => s.id === id);
        if (method === "DELETE") {
          exercise.performed.splice(index, 1);
          return new Response(null, { status: 204 });
        }
        exercise.performed[index] = { ...exercise.performed[index], ...body };
        return new Response(JSON.stringify(exercise.performed[index]), { status: 200 });
      }
      return new Response(
        JSON.stringify({
          id: 1, mesocycle_id: 1, week_id: 1, week_number: 2, workout_template_id: 1,
          workout_template_name: "Push A", day_number: 1, training_days_per_week: 3,
          status: "in_progress", started_at: "2026-11-23T10:00:00Z", completed_at: null,
          performed_exercises: state.map((e) => ({
            id: e.id, template_exercise_id: e.id, exercise_id: e.id, exercise_name: e.name,
            order_performed: e.id, ...(e.plan ?? { plan_source: "athlete", plan_reason: null }),
            prescribed_sets: e.prescribed, performed_sets: e.performed,
          })),
        }),
        { status: 200 }
      );
    })
  );
  return writes;
}

// One exercise, Bench Press, with nothing logged yet unless given.
function serve(prescribed: PrescribedSet[], plan?: Plan, performed?: SetPerformance[]) {
  return serveExercises([{ name: "Bench Press", prescribed, plan, performed }]);
}

const bodies = (writes: Write[]) => writes.map((w) => w.body);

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
    const writes = serve([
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

    expect(bodies(writes)).toEqual([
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
    const writes = serve([
      prescribedSet(101, 1, { set_type: "warmup_set", target_weight: 20, target_rpe: null }),
    ]);
    render(<WorkoutPage sessionId={1} onExit={() => {}} />);
    await screen.findByText("Bench Press");

    expect(activeSet().queryByLabelText("RPE")).toBeNull();
    fill("reps", "10");
    await logActiveSet("1/1 sets");

    expect(bodies(writes)).toEqual([
      expect.objectContaining({ set_prescription_id: 101, actual_reps: 10, actual_rpe: null }),
    ]);
  });

  it("keeps the note box behind + Note until it's wanted (A1)", async () => {
    const writes = serve([prescribedSet(101, 1), prescribedSet(102, 2)]);
    render(<WorkoutPage sessionId={1} onExit={() => {}} />);
    await screen.findByText("Bench Press");

    expect(activeSet().queryByLabelText("Note")).toBeNull();
    // On the set's heading line, out of the way of the boxes.
    const toggle = activeSet().getByRole("button", { name: "+ Note" });
    expect(toggle.closest(".set-form-heading")?.textContent).toMatch(/^Set 1/);
    fireEvent.click(toggle);
    fill("Note", "Felt the left shoulder");
    fill("reps", "9");
    fill("RPE", "8");
    await logActiveSet("1/2 sets");

    expect(bodies(writes)).toEqual([expect.objectContaining({ notes: "Felt the left shoulder" })]);
    // The next set's box is closed again, and the logged note still shows.
    expect(activeSet().queryByLabelText("Note")).toBeNull();
    expect(screen.getByText("Felt the left shoulder")).toBeTruthy();
  });

  it("closes the note box again with − Note, dropping what was typed", async () => {
    const writes = serve([prescribedSet(101, 1), prescribedSet(102, 2)]);
    render(<WorkoutPage sessionId={1} onExit={() => {}} />);
    await screen.findByText("Bench Press");

    fireEvent.click(activeSet().getByRole("button", { name: "+ Note" }));
    fill("Note", "Wrong set");
    // In the same place on the heading line.
    const close = activeSet().getByRole("button", { name: "− Note" });
    expect(close.closest(".set-form-heading")?.textContent).toMatch(/^Set 1/);
    fireEvent.click(close);
    expect(activeSet().queryByLabelText("Note")).toBeNull();

    // Opened again, the box is empty.
    fireEvent.click(activeSet().getByRole("button", { name: "+ Note" }));
    expect(activeSet().getByLabelText("Note")).toHaveProperty("value", "");
    fireEvent.click(activeSet().getByRole("button", { name: "− Note" }));
    fill("reps", "9");
    fill("RPE", "8");
    await logActiveSet("1/2 sets");

    expect(bodies(writes)).toEqual([expect.objectContaining({ notes: null })]);
  });

  it("corrects a logged set, which stays paired with its plan (A3)", async () => {
    const writes = serve(
      [prescribedSet(101, 1), prescribedSet(102, 2)],
      undefined,
      [loggedSet(71, 101, { actual_weight: 60, actual_reps: 9, actual_rpe: 8, notes: "Grip slipped" })]
    );
    render(<WorkoutPage sessionId={1} onExit={() => {}} />);
    await screen.findByText("Bench Press");

    fireEvent.click(screen.getByRole("button", { name: /Set 1.*Done: 60 kg × 9 @ RPE 8/ }));
    const form = within(screen.getByRole("button", { name: "Save" }).closest(".set-row") as HTMLElement);
    // Only this set is open: the next set waits until the correction is done.
    expect(screen.queryByRole("button", { name: "Log set" })).toBeNull();
    expect(form.getByLabelText("kg")).toHaveProperty("value", "60");
    expect(form.getByLabelText("reps")).toHaveProperty("value", "9");
    expect(form.getByLabelText("RPE")).toHaveProperty("value", "8");
    expect(form.getByLabelText("Note")).toHaveProperty("value", "Grip slipped");

    fireEvent.change(form.getByLabelText("reps"), { target: { value: "10" } });
    fireEvent.click(form.getByRole("button", { name: "Save" }));

    expect(await screen.findByText("Done: 60 kg × 10 @ RPE 8")).toBeTruthy();
    expect(writes).toEqual([{
      method: "PUT",
      url: expect.stringContaining("/set-performances/71"),
      body: { actual_weight: 60, actual_reps: 10, actual_rpe: 8, notes: "Grip slipped" },
    }]);
    // Set 2 is offered next again.
    expect(screen.getByRole("button", { name: "Log set" })).toBeTruthy();
  });

  it("removes a logged set's note with − Note when the correction is saved", async () => {
    const writes = serve(
      [prescribedSet(101, 1), prescribedSet(102, 2)],
      undefined,
      [loggedSet(71, 101, { actual_weight: 60, actual_reps: 9, actual_rpe: 8, notes: "Grip slipped" })]
    );
    render(<WorkoutPage sessionId={1} onExit={() => {}} />);
    await screen.findByText("Bench Press");

    fireEvent.click(screen.getByRole("button", { name: /Set 1.*Done: 60 kg × 9 @ RPE 8/ }));
    const form = within(screen.getByRole("button", { name: "Save" }).closest(".set-row") as HTMLElement);
    // A set with a note opens with it showing, so the button reads − Note.
    fireEvent.click(form.getByRole("button", { name: "− Note" }));
    expect(form.queryByLabelText("Note")).toBeNull();
    fireEvent.click(form.getByRole("button", { name: "Save" }));

    await vi.waitFor(() =>
      expect(writes).toEqual([{
        method: "PUT",
        url: expect.stringContaining("/set-performances/71"),
        body: { actual_weight: 60, actual_reps: 9, actual_rpe: 8, notes: null },
      }])
    );
  });

  it("removes a logged set only after asking, and it can be logged again (A3)", async () => {
    const writes = serve([prescribedSet(101, 1), prescribedSet(102, 2)], undefined, [loggedSet(71, 101)]);
    render(<WorkoutPage sessionId={1} onExit={() => {}} />);
    await screen.findByText("1/2 sets");

    fireEvent.click(screen.getByRole("button", { name: /Set 1/ }));
    fireEvent.click(screen.getByRole("button", { name: "Remove set" }));
    expect(writes).toEqual([]);
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Remove set" }));

    expect(await screen.findByText("0/2 sets")).toBeTruthy();
    expect(writes).toEqual([
      { method: "DELETE", url: expect.stringContaining("/set-performances/71"), body: null },
    ]);
    expect(activeSet().getByLabelText("kg")).toHaveProperty("value", "60");
  });

  it("collapses an exercise by tapping its name, or all of them at once (A2)", async () => {
    serveExercises([
      { name: "Bench Press", prescribed: [prescribedSet(101, 1)] },
      { name: "Overhead Press", prescribed: [prescribedSet(201, 1)] },
    ]);
    render(<WorkoutPage sessionId={1} onExit={() => {}} />);
    const bench = await screen.findByRole("button", { name: /Bench Press/ });
    const press = screen.getByRole("button", { name: /Overhead Press/ });
    expect(screen.getAllByRole("button", { name: "Log set" })).toHaveLength(2);

    fireEvent.click(bench);
    expect(bench.getAttribute("aria-expanded")).toBe("false");
    expect(screen.getAllByRole("button", { name: "Log set" })).toHaveLength(1);

    fireEvent.click(screen.getByRole("button", { name: "Collapse all" }));
    expect(press.getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByRole("button", { name: "Log set" })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Expand all" }));
    expect(screen.getAllByRole("button", { name: "Log set" })).toHaveLength(2);
  });

  it("opens with finished exercises collapsed, but doesn't collapse one as it's finished (A2)", async () => {
    serveExercises([
      { name: "Bench Press", prescribed: [prescribedSet(101, 1)], performed: [loggedSet(71, 101)] },
      { name: "Overhead Press", prescribed: [prescribedSet(201, 1)] },
    ]);
    render(<WorkoutPage sessionId={1} onExit={() => {}} />);

    const bench = await screen.findByRole("button", { name: /Bench Press/ });
    const press = screen.getByRole("button", { name: /Overhead Press/ });
    expect(bench.getAttribute("aria-expanded")).toBe("false");
    expect(press.getAttribute("aria-expanded")).toBe("true");

    fill("reps", "9");
    fill("RPE", "8");
    fireEvent.click(screen.getByRole("button", { name: "Log set" }));
    await vi.waitFor(() => expect(press.textContent).toContain("1/1 sets"));
    expect(press.getAttribute("aria-expanded")).toBe("true");
  });
});
