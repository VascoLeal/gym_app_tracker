import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MesocycleBuilderPage } from "./MesocycleBuilderPage";

vi.mock("../auth/AuthContext", () => ({
  useAuth: () => ({ token: "test-token" }),
}));

function draft(order: string[]) {
  return {
    id: 7, athlete_id: 1, name: "Block 1", number_of_weeks: 4, final_week_strategy: "normal",
    status: "draft", sessions_completed: 0, current_week_number: 1, current_day_number: 1,
    training_days_per_week: 1, next_workout_template_id: 3, in_progress_session_id: null,
    weeks: [],
    workout_templates: [{
      id: 3, name: "Push", order_in_split: 1,
      exercises: order.map((name, i) => ({
        id: 100 + i, exercise_id: 10 + i, exercise_name: name, order_in_workout: i + 1,
      })),
    }],
  };
}

// The backend for these tests: one library, one draft, and a record of every
// write the screen sends.
function serve() {
  const writes: { method: string; url: string; body: unknown }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method && init.method !== "GET") {
        writes.push({ method: init.method, url, body: init.body ? JSON.parse(String(init.body)) : null });
        if (url.endsWith("/mesocycles")) {
          // A new draft has no training days yet.
          const created = { ...draft([]), id: 42, workout_templates: [], training_days_per_week: 0 };
          return new Response(JSON.stringify(created), { status: 201 });
        }
        return new Response(JSON.stringify([]), { status: 200 });
      }
      if (url.endsWith("/exercises")) return new Response(JSON.stringify([]), { status: 200 });
      return new Response(JSON.stringify(draft(["Bench", "Fly", "Dips"])), { status: 200 });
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

  it("offers the final week options by name, not the old deload wording", async () => {
    serve();
    render(<MesocycleBuilderPage mesocycleId={null} onCreated={() => {}} onDone={() => {}} />);

    const select = (await screen.findByLabelText("Final week")) as HTMLSelectElement;
    expect(Array.from(select.options).map((o) => [o.value, o.textContent])).toEqual([
      ["normal", "Normal week"],
      ["reduced_load", "Reduced load (deload)"],
      ["rest", "Rest (deload)"],
      ["strength_test", "Strength test"],
    ]);
  });
});
