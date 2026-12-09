import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Mesocycle } from "../api/mesocycles";
import { HomePage } from "./HomePage";

vi.mock("../auth/AuthContext", () => ({
  useAuth: () => ({ token: "test-token", athlete: { email: "lifter@example.com" } }),
}));

function mesocycle(id: number, name: string, overrides: Partial<Mesocycle> = {}): Mesocycle {
  return {
    id, athlete_id: 1, name, number_of_weeks: 6, final_week_strategy: "rest",
    status: "draft", sessions_completed: 0, current_week_number: 1, current_day_number: 1,
    training_days_per_week: 2, next_workout_template_id: null, in_progress_session_id: null,
    weeks: [], workout_templates: [],
    ...overrides,
  };
}

const ACTIVE = mesocycle(1, "Spring Block", {
  status: "active", sessions_completed: 4, current_week_number: 2, current_day_number: 2,
  training_days_per_week: 3, next_workout_template_id: 12,
  workout_templates: [
    { id: 11, name: "Push", order_in_split: 1, exercises: [] },
    { id: 12, name: "Pull", order_in_split: 2, exercises: [] },
    { id: 13, name: "Legs", order_in_split: 3, exercises: [] },
  ],
});

// The server's list, in the server's order, plus a record of every write.
function serve(list: Mesocycle[]) {
  const writes: { method: string; url: string; body: unknown }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method && init.method !== "GET") {
        writes.push({ method: init.method, url, body: init.body ? JSON.parse(String(init.body)) : null });
        return new Response(init.method === "DELETE" ? null : "[]", {
          status: init.method === "DELETE" ? 204 : 200,
        });
      }
      return new Response(JSON.stringify(list), { status: 200 });
    })
  );
  return writes;
}

function renderHome(overrides: Partial<Parameters<typeof HomePage>[0]> = {}) {
  render(
    <HomePage
      onOpenSession={() => {}}
      onCreateMesocycle={() => {}}
      onEditMesocycle={() => {}}
      onViewMesocycle={() => {}}
      onOpenExerciseLibrary={() => {}}
      onOpenGymWeights={() => {}}
      {...overrides}
    />
  );
}

function draftCard(name: string) {
  return within(screen.getByRole("heading", { name }).closest(".mesocycle-card") as HTMLElement);
}

// Each draft card's actions, left to right.
function draftActions(name: string) {
  const row = draftCard(name).getByRole("button", { name: "Delete draft" }).parentElement!;
  return Array.from(row.children, (child) => child.textContent);
}

describe("HomePage", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    // Which sections are open is remembered on the phone (C1).
    localStorage.clear();
  });

  it("shows the active block's week and day, and opens its viewer (D-2, D-4)", async () => {
    serve([ACTIVE]);
    const onViewMesocycle = vi.fn();
    renderHome({ onViewMesocycle });

    expect(await screen.findByText("Week 2 · Day 2 of 3")).toBeTruthy();
    expect(screen.getByText(/Pull/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "View mesocycle" }));
    expect(onViewMesocycle).toHaveBeenCalledWith(1);
  });

  it("marks the first draft up next and moves drafts with the arrows (D-1)", async () => {
    const writes = serve([ACTIVE, mesocycle(2, "Block A"), mesocycle(3, "Block B")]);
    renderHome();

    await screen.findByText("Block A");
    expect(draftCard("Block A").getByText("Draft · 6 weeks · 2 training days · Final week: Rest")).toBeTruthy();
    expect(draftCard("Block A").getByText("Up next")).toBeTruthy();
    expect(draftCard("Block B").queryByText("Up next")).toBeNull();
    expect(draftCard("Block A").getByRole("button", { name: "Move Block A up" })).toHaveProperty("disabled", true);
    expect(draftCard("Block B").getByRole("button", { name: "Move Block B down" })).toHaveProperty("disabled", true);

    fireEvent.click(screen.getByRole("button", { name: "Move Block B up" }));
    await vi.waitFor(() =>
      expect(writes).toEqual([
        { method: "PATCH", url: expect.stringContaining("/mesocycles/3/order"), body: { new_position: 1 } },
      ])
    );
  });

  it("deletes a draft only after the second tap, and Keep it sends nothing", async () => {
    const writes = serve([mesocycle(2, "Block A")]);
    renderHome();

    fireEvent.click(await screen.findByRole("button", { name: "Delete draft" }));
    expect(screen.getByRole("alertdialog").textContent).toContain("can't be undone");
    fireEvent.click(screen.getByRole("button", { name: "Keep it" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(writes).toEqual([]);

    fireEvent.click(screen.getByRole("button", { name: "Delete draft" }));
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Delete draft" }));
    await vi.waitFor(() =>
      expect(writes).toEqual([
        { method: "DELETE", url: expect.stringContaining("/mesocycles/2"), body: null },
      ])
    );
  });

  it("lists completed and stopped mesocycles under History and opens them", async () => {
    serve([
      ACTIVE,
      mesocycle(2, "Block A"),
      mesocycle(9, "Winter Block", { status: "abandoned", sessions_completed: 5 }),
      mesocycle(8, "Autumn Block", { status: "completed", sessions_completed: 1 }),
    ]);
    const onViewMesocycle = vi.fn();
    renderHome({ onViewMesocycle });

    // History starts closed, saying how many it holds (C1).
    fireEvent.click(await screen.findByRole("button", { name: "History · 2" }));
    const stopped = screen.getByRole("button", { name: /Winter Block/ });
    expect(stopped.textContent).toContain("Stopped · 6 weeks · 5 workouts done");
    expect(screen.getByRole("button", { name: /Autumn Block/ }).textContent).toContain(
      "Completed · 6 weeks · 1 workout done"
    );
    // Finished mesocycles are history: no workout to start, no planning.
    expect(screen.getAllByRole("button", { name: /Start Workout/ })).toHaveLength(1);

    fireEvent.click(stopped);
    expect(onViewMesocycle).toHaveBeenCalledWith(9);
  });

  it("says 1 week and 1 training day, and names a normal final week plainly (B6)", async () => {
    serve([mesocycle(2, "Test week", { number_of_weeks: 1, final_week_strategy: "normal", training_days_per_week: 1 })]);
    renderHome();

    expect(await screen.findByText("Draft · 1 week · 1 training day · Final week: Normal")).toBeTruthy();
  });

  it("shows why a workout can't start, and reloads so Continue Workout appears (B2)", async () => {
    // Started on another phone: this screen still offers Start Workout.
    let list = [ACTIVE];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (_url: string, init?: RequestInit) => {
        if (init?.method === "POST") {
          list = [{ ...ACTIVE, in_progress_session_id: 77 }];
          return new Response(
            JSON.stringify({ detail: "The Pull workout is already in progress. Continue it instead." }),
            { status: 409 }
          );
        }
        return new Response(JSON.stringify(list), { status: 200 });
      })
    );
    const onOpenSession = vi.fn();
    renderHome({ onOpenSession });

    fireEvent.click(await screen.findByRole("button", { name: "Start Workout" }));

    expect(
      await screen.findByText("The Pull workout is already in progress. Continue it instead.")
    ).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: "Continue Workout" }));
    expect(onOpenSession).toHaveBeenCalledWith(77);
  });

  it("shows no History heading while nothing has finished", async () => {
    serve([ACTIVE, mesocycle(2, "Block A")]);
    renderHome();

    await screen.findByText("Block A");
    expect(screen.queryByRole("heading", { name: /^History/ })).toBeNull();
  });

  it("opens and closes Drafts and History from their headings, and remembers it (C1)", async () => {
    const list = [
      ACTIVE,
      mesocycle(2, "Block A"),
      mesocycle(3, "Block B"),
      mesocycle(9, "Winter Block", { status: "abandoned", sessions_completed: 5 }),
    ];
    serve(list);
    renderHome();

    // Drafts start open and History closed.
    const drafts = await screen.findByRole("button", { name: "Drafts" });
    expect(drafts.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByRole("heading", { name: "Block A" })).toBeTruthy();
    const history = screen.getByRole("button", { name: "History · 1" });
    expect(history.getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByRole("button", { name: /Winter Block/ })).toBeNull();

    fireEvent.click(drafts);
    expect(screen.getByRole("button", { name: "Drafts · 2" }).getAttribute("aria-expanded")).toBe(
      "false"
    );
    expect(screen.queryByRole("heading", { name: "Block A" })).toBeNull();
    fireEvent.click(history);
    expect(screen.getByRole("button", { name: /Winter Block/ })).toBeTruthy();
    // The active block and New mesocycle stay whatever is closed.
    expect(screen.getByRole("button", { name: "Start Workout" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "New mesocycle" })).toBeTruthy();

    // Home opened again on this phone: as it was left.
    cleanup();
    serve(list);
    renderHome();
    expect(await screen.findByRole("button", { name: "Drafts · 2" })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Winter Block/ })).toBeTruthy();
  });

  it("starts from the defaults when what it remembered can't be read", async () => {
    localStorage.setItem("voacs_home_sections", "{not json");
    serve([mesocycle(2, "Block A"), mesocycle(9, "Winter Block", { status: "completed" })]);
    renderHome();

    expect((await screen.findByRole("button", { name: "Drafts" })).getAttribute("aria-expanded")).toBe(
      "true"
    );
    expect(screen.getByRole("button", { name: "History · 1" })).toBeTruthy();
  });

  it("keeps Delete draft first in its card's row however many drafts there are", async () => {
    serve([mesocycle(2, "Block A")]);
    renderHome();
    await screen.findByText("Block A");
    expect(draftActions("Block A")).toEqual(["Delete draft"]);

    cleanup();
    serve([mesocycle(2, "Block A"), mesocycle(3, "Block B")]);
    renderHome();
    await screen.findByText("Block B");
    // Delete at the left, as with one draft; the arrows after it, at the right.
    expect(draftActions("Block A")).toEqual(["Delete draft", "↑↓"]);
    expect(draftActions("Block B")).toEqual(["Delete draft", "↑↓"]);
  });

  it("opens the gym weights screen", async () => {
    serve([ACTIVE]);
    const onOpenGymWeights = vi.fn();
    renderHome({ onOpenGymWeights });

    fireEvent.click(await screen.findByRole("button", { name: "Gym weights" }));
    expect(onOpenGymWeights).toHaveBeenCalled();
  });
});
