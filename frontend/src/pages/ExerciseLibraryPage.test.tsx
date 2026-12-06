import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ExerciseLibraryPage } from "./ExerciseLibraryPage";

vi.mock("../auth/AuthContext", () => ({
  useAuth: () => ({ token: "test-token" }),
}));

const BENCH = {
  id: 1,
  name: "Barbell Bench Press",
  description: "",
  equipment_name: "Barbell",
  movement_category: "horizontal_push",
  exercise_type: "compound",
  notes: "",
  // 0.4 isn't one of the form's tiers: the 2026-12 muscle merge produced it.
  muscles: [
    { muscle_name: "Chest", contribution: 1.0 },
    { muscle_name: "Triceps", contribution: 0.4 },
  ],
};

function serve() {
  const writes: { method: string; body: Record<string, unknown> }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_url: string, init?: RequestInit) => {
      if (init?.method === "POST" || init?.method === "PATCH") {
        const body = JSON.parse(String(init.body));
        writes.push({ method: init.method, body });
        return new Response(JSON.stringify({ ...BENCH, ...body }), { status: 200 });
      }
      return new Response(JSON.stringify([BENCH]), { status: 200 });
    })
  );
  return writes;
}

describe("ExerciseLibraryPage", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("creates an exercise with muscles only: no set types, tempos or rep range", async () => {
    const writes = serve();
    render(<ExerciseLibraryPage onDone={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: "New exercise" }));

    expect(screen.queryByText(/set types/i)).toBeNull();
    expect(screen.queryByText(/tempos/i)).toBeNull();
    expect(screen.queryByLabelText(/rep/i)).toBeNull();

    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Cable Fly" } });
    fireEvent.change(screen.getByLabelText("Chest"), { target: { value: "1" } });
    fireEvent.click(screen.getByRole("button", { name: "Create exercise" }));

    await screen.findByRole("button", { name: "New exercise" });
    expect(writes).toHaveLength(1);
    expect(writes[0].body.muscles).toEqual([{ muscle_name: "Chest", contribution: 1 }]);
    expect(Object.keys(writes[0].body).sort()).toEqual([
      "description", "equipment_name", "exercise_type", "movement_category", "muscles", "name", "notes",
    ]);
  });

  it("keeps a contribution that isn't one of the tiers when saving an edit", async () => {
    const writes = serve();
    render(<ExerciseLibraryPage onDone={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));

    const triceps = screen.getByLabelText("Triceps") as HTMLSelectElement;
    expect(triceps.value).toBe("0.4");
    expect(triceps.selectedOptions[0].textContent).toBe("Custom (0.4)");

    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await screen.findByRole("button", { name: "New exercise" });

    expect(writes[0].body.muscles).toEqual(
      expect.arrayContaining([{ muscle_name: "Triceps", contribution: 0.4 }])
    );
  });
});
