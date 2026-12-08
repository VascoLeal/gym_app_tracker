import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MesocycleBuilderPage } from "./MesocycleBuilderPage";

vi.mock("../auth/AuthContext", () => ({
  useAuth: () => ({ token: "test-token" }),
}));

function draft(order: string[], weeks = 4) {
  return {
    id: 7, athlete_id: 1, name: "Block 1", number_of_weeks: weeks, final_week_strategy: "normal",
    status: "draft", sessions_completed: 0, current_week_number: 1, current_day_number: 1,
    training_days_per_week: 1, next_workout_template_id: 3, in_progress_session_id: null,
    weeks: Array.from({ length: weeks }, (_, i) => ({
      id: 1001 + i, week_number: i + 1, is_deload: false, target_rpe: 7,
    })),
    workout_templates: [{
      id: 3, name: "Push", order_in_split: 1,
      exercises: order.map((name, i) => ({
        id: 100 + i, exercise_id: 10 + i, exercise_name: name, order_in_workout: i + 1,
      })),
    }],
  };
}

// One exercise's plan for one week, as the server lists them.
function plan(slotId: number, weekId: number, source: string) {
  return {
    id: slotId * 10000 + weekId, template_exercise_id: slotId, week_id: weekId, notes: "", source,
    reason: null, trained: false,
    sets: [{ id: weekId, set_number: 1, set_type: "straight_set", tempo: "normal", rep_range_min: 8,
      rep_range_max: 10, target_rpe: 7, target_weight: 100 }],
  };
}

// The backend for these tests: one library, one draft (Bench, Fly, Dips, as
// slots 100–102) and its plans by week id, and a record of every write the
// screen sends. Editing the draft's details answers with the changed draft.
function serve({ weeks = 4, plans = {} }: { weeks?: number; plans?: Record<number, unknown[]> } = {}) {
  const writes: { method: string; url: string; body: unknown }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
      if (init?.method && init.method !== "GET") {
        const body = init.body ? JSON.parse(String(init.body)) : null;
        writes.push({ method: init.method, url, body });
        if (url.endsWith("/mesocycles")) {
          // A new draft has no training days yet.
          const created = { ...draft([]), id: 42, workout_templates: [], training_days_per_week: 0 };
          return json(created, 201);
        }
        if (init.method === "PATCH" && url.endsWith("/mesocycles/7")) {
          return json({ ...draft(["Bench", "Fly", "Dips"], body.number_of_weeks), ...body });
        }
        return json([]);
      }
      if (url.endsWith("/exercises")) return json([]);
      const week = url.match(/\/weeks\/(\d+)\/prescriptions$/);
      if (week) return json(plans[Number(week[1])] ?? []);
      return json(draft(["Bench", "Fly", "Dips"], weeks));
    })
  );
  return writes;
}

describe("MesocycleBuilderPage", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("cancelling a new mesocycle goes back without creating anything", async () => {
    const writes = serve();
    const onDone = vi.fn();
    render(<MesocycleBuilderPage mesocycleId={null} onCreated={() => {}} onDone={onDone} />);

    fireEvent.click(await screen.findByRole("button", { name: "Cancel" }));

    expect(onDone).toHaveBeenCalledOnce();
    expect(writes).toEqual([]);
  });

  it("moves a draft's exercise up or down one place", async () => {
    const writes = serve();
    render(<MesocycleBuilderPage mesocycleId={7} onCreated={() => {}} onDone={() => {}} />);

    fireEvent.click(await screen.findByRole("button", { name: "Move Fly up" }));
    fireEvent.click(screen.getByRole("button", { name: "Move Fly down" }));

    expect(screen.getByRole("button", { name: "Move Bench up" })).toHaveProperty("disabled", true);
    expect(screen.getByRole("button", { name: "Move Dips down" })).toHaveProperty("disabled", true);
    await vi.waitFor(() =>
      expect(writes).toEqual([
        { method: "PATCH", url: expect.stringContaining("/template-exercises/101/order"), body: { new_position: 1 } },
        { method: "PATCH", url: expect.stringContaining("/template-exercises/101/order"), body: { new_position: 3 } },
      ])
    );
  });

  it("creates a draft from name, length and final week only, then opens it", async () => {
    const writes = serve();
    const onCreated = vi.fn();
    render(<MesocycleBuilderPage mesocycleId={null} onCreated={onCreated} onDone={() => {}} />);

    fireEvent.change(await screen.findByLabelText("Name"), { target: { value: "Block 2" } });
    fireEvent.change(screen.getByLabelText(/Length/), { target: { value: "6" } });
    fireEvent.change(screen.getByLabelText("Final week"), { target: { value: "rest" } });
    expect(screen.queryByText(/training day name/i)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Create draft" }));

    await vi.waitFor(() => expect(onCreated).toHaveBeenCalledWith(42));
    expect(writes).toEqual([
      {
        method: "POST",
        url: expect.stringContaining("/mesocycles"),
        body: { name: "Block 2", number_of_weeks: 6, final_week_strategy: "rest" },
      },
    ]);
    // It lands on the new draft's training days, which are still empty.
    expect(await screen.findByText(/No training days yet/)).toBeTruthy();
  });

  it("offers the final week options by their plain names (B6)", async () => {
    serve();
    render(<MesocycleBuilderPage mesocycleId={null} onCreated={() => {}} onDone={() => {}} />);

    const select = (await screen.findByLabelText("Final week")) as HTMLSelectElement;
    expect(Array.from(select.options).map((o) => [o.value, o.textContent])).toEqual([
      ["normal", "Normal"],
      ["reduced_load", "Reduced load"],
      ["rest", "Rest"],
      ["strength_test", "Strength test"],
    ]);
  });

  it("starts a new mesocycle at 4 weeks, and takes 1 to 52 (B5)", async () => {
    serve();
    render(<MesocycleBuilderPage mesocycleId={null} onCreated={() => {}} onDone={() => {}} />);
    fireEvent.change(await screen.findByLabelText("Name"), { target: { value: "Block 2" } });

    const length = screen.getByLabelText("Length (weeks, 1–52)") as HTMLInputElement;
    expect(length.value).toBe("4");
    const create = screen.getByRole("button", { name: "Create draft" });
    for (const [typed, allowed] of [["52", true], ["53", false], ["0", false], ["", false], ["1", true]] as const) {
      fireEvent.change(length, { target: { value: typed } });
      expect(create).toHaveProperty("disabled", !allowed);
    }
    fireEvent.change(length, { target: { value: "53" } });
    expect(screen.getByText("A mesocycle can be 1 to 52 weeks long.")).toBeTruthy();
  });

  it("ends a 1-week mesocycle with a normal week, keeping the choice for longer ones (B5)", async () => {
    const writes = serve();
    render(<MesocycleBuilderPage mesocycleId={null} onCreated={() => {}} onDone={() => {}} />);
    fireEvent.change(await screen.findByLabelText("Name"), { target: { value: "Test week" } });
    const finalWeek = screen.getByLabelText("Final week") as HTMLSelectElement;
    fireEvent.change(finalWeek, { target: { value: "rest" } });

    fireEvent.change(screen.getByLabelText(/Length/), { target: { value: "1" } });
    expect(finalWeek.value).toBe("normal");
    expect(finalWeek.disabled).toBe(true);
    expect(screen.getByText(/its only week is week 1/)).toBeTruthy();

    fireEvent.change(screen.getByLabelText(/Length/), { target: { value: "5" } });
    expect(finalWeek.value).toBe("rest");
    fireEvent.change(screen.getByLabelText(/Length/), { target: { value: "1" } });
    fireEvent.click(screen.getByRole("button", { name: "Create draft" }));

    await vi.waitFor(() =>
      expect(writes.map((w) => w.body)).toEqual([
        { name: "Test week", number_of_weeks: 1, final_week_strategy: "normal" },
      ])
    );
  });

  it("changes a draft's name, length and final week (B1)", async () => {
    const writes = serve();
    render(<MesocycleBuilderPage mesocycleId={7} onCreated={() => {}} onDone={() => {}} />);
    expect(await screen.findByText("4 weeks · Final week: Normal · Draft")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Edit details" }));
    expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe("Block 1");
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Block 1b" } });
    fireEvent.change(screen.getByLabelText(/Length/), { target: { value: "6" } });
    fireEvent.change(screen.getByLabelText("Final week"), { target: { value: "strength_test" } });
    fireEvent.click(screen.getByRole("button", { name: "Save details" }));

    expect(await screen.findByText("6 weeks · Final week: Strength test · Draft")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Block 1b" })).toBeTruthy();
    expect(writes).toEqual([
      {
        method: "PATCH",
        url: expect.stringContaining("/mesocycles/7"),
        body: { name: "Block 1b", number_of_weeks: 6, final_week_strategy: "strength_test" },
      },
    ]);
  });

  it("asks before shortening a draft removes plans you made (B1)", async () => {
    // Weeks 5–8 (ids 1005–1008): Bench's week 6 is the athlete's, Fly's
    // week 7 is the engine's.
    const writes = serve({
      weeks: 8,
      plans: { 1006: [plan(100, 1006, "athlete")], 1007: [plan(101, 1007, "projected")] },
    });
    render(<MesocycleBuilderPage mesocycleId={7} onCreated={() => {}} onDone={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit details" }));
    fireEvent.change(screen.getByLabelText(/Length/), { target: { value: "4" } });
    fireEvent.click(screen.getByRole("button", { name: "Save details" }));

    const dialog = within(await screen.findByRole("alertdialog"));
    expect(dialog.getByText(
      "Weeks 5–8 have plans you made yourself, for Bench. Shortening to 4 weeks removes them, and this can't be undone."
    )).toBeTruthy();
    // The form waits while it asks: its fieldset disables every box in it.
    expect(screen.getByLabelText(/Length/).matches(":disabled")).toBe(true);
    fireEvent.click(dialog.getByRole("button", { name: "Go back" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(writes).toEqual([]);

    fireEvent.click(screen.getByRole("button", { name: "Save details" }));
    fireEvent.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Shorten to 4 weeks" })
    );
    expect(await screen.findByText("4 weeks · Final week: Normal · Draft")).toBeTruthy();
    expect(writes).toEqual([
      {
        method: "PATCH",
        url: expect.stringContaining("/mesocycles/7"),
        body: { name: "Block 1", number_of_weeks: 4, final_week_strategy: "normal" },
      },
    ]);
  });

  it("shortens without asking when the weeks it removes are only the engine's", async () => {
    const writes = serve({ weeks: 8, plans: { 1007: [plan(101, 1007, "projected")] } });
    render(<MesocycleBuilderPage mesocycleId={7} onCreated={() => {}} onDone={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit details" }));
    fireEvent.change(screen.getByLabelText(/Length/), { target: { value: "6" } });
    fireEvent.click(screen.getByRole("button", { name: "Save details" }));

    expect(await screen.findByText("6 weeks · Final week: Normal · Draft")).toBeTruthy();
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(writes.map((w) => w.body)).toEqual([
      { name: "Block 1", number_of_weeks: 6, final_week_strategy: "normal" },
    ]);
  });
});
