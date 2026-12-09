import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { GymWeights } from "../api/gymWeights";
import { GymWeightsPage } from "./GymWeightsPage";

vi.mock("../auth/AuthContext", () => ({
  useAuth: () => ({ token: "test-token" }),
}));

const BARBELL: GymWeights = {
  equipment_name: "Barbell",
  is_default: true,
  tiers: [{ from_weight: 5, step: 5, sample: [5, 10, 15, null] }],
};
const DUMBBELL: GymWeights = {
  equipment_name: "Dumbbell",
  is_default: true,
  tiers: [
    { from_weight: 1, step: 1, sample: [1, 2, 3, null, 9] },
    { from_weight: 10, step: 2.5, sample: [10, 12.5, 15, null] },
  ],
};
const CABLE: GymWeights = {
  equipment_name: "Cable Machine",
  is_default: false,
  tiers: [{ from_weight: 1.25, step: 1.25, sample: [1.25, 2.5, 3.75, null] }],
};
const OTHER: GymWeights = {
  equipment_name: "Other",
  is_default: true,
  tiers: [{ from_weight: 2.5, step: 2.5, sample: [2.5, 5, 7.5, null] }],
};

const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status });

// Lists `list` on GET; answers every write with `reply`, and records it.
function serve(
  reply: (method: string, body: unknown) => Response = () => json(BARBELL),
  list: GymWeights[] = [BARBELL, DUMBBELL, CABLE]
) {
  const writes: { method: string; url: string; body: unknown }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      if (method === "GET") return json(list);
      const body = init?.body ? JSON.parse(String(init.body)) : null;
      // The path only: the server's address comes from .env.
      writes.push({ method, url: url.replace(/^https?:\/\/[^/]+/, ""), body });
      return reply(method, body);
    })
  );
  return writes;
}

function renderPage() {
  render(<GymWeightsPage onDone={() => {}} />);
}

function picker() {
  return screen.getByRole("combobox", { name: "Set weights for" }) as HTMLSelectElement;
}

// The types waiting in the "Set weights for…" list.
function listed() {
  return Array.from(picker().options)
    .filter((option) => option.value !== "")
    .map((option) => option.value);
}

// A type not set for the gym yet is chosen from the list.
async function openFromList(name: string) {
  renderPage();
  fireEvent.change(await screen.findByRole("combobox", { name: "Set weights for" }), {
    target: { value: name },
  });
  return within(screen.getByRole("region", { name }));
}

// A type already set for the gym has a card, with Edit.
async function openOwn(name: string) {
  renderPage();
  fireEvent.click(await screen.findByRole("button", { name: `Edit ${name}` }));
  return within(screen.getByRole("region", { name }));
}

function tierBox(card: ReturnType<typeof within>, n: number, label: "From (kg)" | "Every (kg)") {
  return within(card.getByRole("group", { name: `Tier ${n}` })).getByLabelText(label);
}

describe("GymWeightsPage", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("shows the types set for your gym as cards, and every other type in one list (C3)", async () => {
    serve();
    renderPage();

    const cable = within(await screen.findByRole("region", { name: "Cable Machine" }));
    expect(cable.getByText("Your gym")).toBeTruthy();
    expect(cable.getByText("From 1.25 kg, every 1.25 kg")).toBeTruthy();
    expect(cable.getByText("1.25, 2.5, 3.75 …")).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Barbell" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Dumbbell" })).toBeNull();
    expect(listed()).toEqual(["Barbell", "Dumbbell"]);
  });

  it("shows a new athlete only the explanation and the list (C2, C3)", async () => {
    serve(undefined, [BARBELL, DUMBBELL]);
    renderPage();

    await screen.findByRole("combobox", { name: "Set weights for" });
    expect(screen.queryAllByRole("region")).toHaveLength(0);
    expect(listed()).toEqual(["Barbell", "Dumbbell"]);
    for (const line of [
      "The weights your gym has for each type of equipment, so the plan only suggests weights you have available to load.",
      "The first tier's “From” is the lightest weight.",
      "“Every” is the jump in total weight.",
      "Each tier runs until the next one starts.",
    ]) {
      expect(screen.getByText(line)).toBeTruthy();
    }
  });

  it("opens a type from the list with its default, and Cancel puts it back", async () => {
    const writes = serve();
    const card = await openFromList("Dumbbell");

    expect(card.getByText("Default")).toBeTruthy();
    expect(tierBox(card, 1, "From (kg)")).toHaveProperty("value", "1");
    expect(tierBox(card, 2, "From (kg)")).toHaveProperty("value", "10");
    expect(tierBox(card, 2, "Every (kg)")).toHaveProperty("value", "2.5");
    // One thing at a time: the list and the other cards wait.
    expect(picker().disabled).toBe(true);
    expect(
      (screen.getByRole("button", { name: "Edit Cable Machine" }) as HTMLButtonElement).disabled
    ).toBe(true);

    fireEvent.click(card.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("region", { name: "Dumbbell" })).toBeNull();
    expect(picker().disabled).toBe(false);
    expect(listed()).toEqual(["Barbell", "Dumbbell"]);
    expect(writes).toEqual([]);
  });

  it("saves your gym's dumbbells as a card, taking a comma as the decimal mark", async () => {
    const saved: GymWeights = {
      equipment_name: "Dumbbell",
      is_default: false,
      tiers: [
        { from_weight: 1, step: 1, sample: [1, 2, 3, null, 9] },
        { from_weight: 10, step: 2, sample: [10, 12, 14, null, 18] },
        { from_weight: 20, step: 2.5, sample: [20, 22.5, 25, null] },
      ],
    };
    const writes = serve(() => json(saved));
    const card = await openFromList("Dumbbell");

    fireEvent.change(tierBox(card, 2, "Every (kg)"), { target: { value: "2" } });
    fireEvent.click(card.getByRole("button", { name: "+ Add a tier" }));
    fireEvent.change(tierBox(card, 3, "From (kg)"), { target: { value: "20" } });
    fireEvent.change(tierBox(card, 3, "Every (kg)"), { target: { value: "2,5" } });
    fireEvent.click(card.getByRole("button", { name: "Save" }));

    // Saved, it's a card like any type set for the gym.
    await screen.findByRole("button", { name: "Edit Dumbbell" });
    const dumbbell = within(screen.getByRole("region", { name: "Dumbbell" }));
    expect(dumbbell.getByText("Your gym")).toBeTruthy();
    expect(dumbbell.getByText("10, 12, 14 … 18")).toBeTruthy();
    expect(listed()).toEqual(["Barbell"]);
    expect(writes).toEqual([
      {
        method: "PUT",
        url: "/gym-weights/Dumbbell",
        body: {
          tiers: [
            { from_weight: 1, step: 1 },
            { from_weight: 10, step: 2 },
            { from_weight: 20, step: 2.5 },
          ],
        },
      },
    ]);
  });

  it("removes a tier", async () => {
    const writes = serve(() => json({ ...DUMBBELL, is_default: false, tiers: [DUMBBELL.tiers[0]] }));
    const card = await openFromList("Dumbbell");

    fireEvent.click(card.getByRole("button", { name: "Remove tier 2" }));
    fireEvent.click(card.getByRole("button", { name: "Save" }));

    await screen.findByRole("button", { name: "Edit Dumbbell" });
    expect(writes[0].body).toEqual({ tiers: [{ from_weight: 1, step: 1 }] });
  });

  it("encodes equipment names with spaces", async () => {
    const writes = serve(() => json(CABLE));
    const card = await openOwn("Cable Machine");

    fireEvent.click(card.getByRole("button", { name: "Save" }));

    await screen.findByRole("button", { name: "Edit Cable Machine" });
    expect(writes[0].url).toBe("/gym-weights/Cable%20Machine");
  });

  it("waits until every box holds a number before saving", async () => {
    serve();
    const card = await openFromList("Barbell");
    const save = card.getByRole("button", { name: "Save" }) as HTMLButtonElement;

    fireEvent.change(tierBox(card, 1, "Every (kg)"), { target: { value: "" } });
    expect(save.disabled).toBe(true);
    fireEvent.change(tierBox(card, 1, "Every (kg)"), { target: { value: "two" } });
    expect(save.disabled).toBe(true);
    fireEvent.change(tierBox(card, 1, "Every (kg)"), { target: { value: "2,5" } });
    expect(save.disabled).toBe(false);
  });

  it("shows the server's reason and keeps the form open", async () => {
    serve(() => json({ detail: "Steps must be at least 0.25 kg." }, 422));
    const card = await openFromList("Barbell");

    fireEvent.change(tierBox(card, 1, "Every (kg)"), { target: { value: "0.1" } });
    fireEvent.click(card.getByRole("button", { name: "Save" }));

    expect(await card.findByText("Steps must be at least 0.25 kg.")).toBeTruthy();
    expect(card.getByRole("button", { name: "Save" })).toBeTruthy();
  });

  it("goes back to the default only after asking, and the type returns to the list", async () => {
    const writes = serve(() =>
      json({
        equipment_name: "Cable Machine",
        is_default: true,
        tiers: [{ from_weight: 2.5, step: 2.5, sample: [2.5, 5, 7.5, null] }],
      })
    );
    const card = await openOwn("Cable Machine");

    fireEvent.click(card.getByRole("button", { name: "Use the default" }));
    expect(writes).toEqual([]);
    fireEvent.click(card.getByRole("button", { name: "Keep mine" }));
    fireEvent.click(card.getByRole("button", { name: "Use the default" }));
    const dialog = within(card.getByRole("alertdialog"));
    fireEvent.click(dialog.getByRole("button", { name: "Use the default" }));

    await vi.waitFor(() =>
      expect(screen.queryByRole("region", { name: "Cable Machine" })).toBeNull()
    );
    expect(listed()).toEqual(["Barbell", "Dumbbell", "Cable Machine"]);
    expect(writes).toEqual([{ method: "DELETE", url: "/gym-weights/Cable%20Machine", body: null }]);
  });

  it("offers no way back to the default when it's already the default", async () => {
    serve();
    const card = await openFromList("Barbell");
    expect(card.queryByRole("button", { name: "Use the default" })).toBeNull();
  });

  it("Cancel discards the changes, and one card is edited at a time", async () => {
    const writes = serve();
    const card = await openOwn("Cable Machine");

    expect(picker().disabled).toBe(true);
    fireEvent.change(tierBox(card, 1, "From (kg)"), { target: { value: "20" } });
    fireEvent.click(card.getByRole("button", { name: "Cancel" }));

    expect(card.getByText("From 1.25 kg, every 1.25 kg")).toBeTruthy();
    expect(picker().disabled).toBe(false);
    expect(writes).toEqual([]);
  });

  it("gives each type's form a hint about that type only (C2)", async () => {
    serve(undefined, [BARBELL, DUMBBELL, OTHER]);
    renderPage();
    const list = await screen.findByRole("combobox", { name: "Set weights for" });
    // The barbell example no longer sits on the page or in every form.
    expect(screen.queryByText(/one plate on each side/)).toBeNull();

    fireEvent.change(list, { target: { value: "Barbell" } });
    const barbell = within(screen.getByRole("region", { name: "Barbell" }));
    expect(
      barbell.getByText("With 1.25 kg plates, a barbell goes up 2.5 kg: one plate on each side.")
    ).toBeTruthy();
    fireEvent.click(barbell.getByRole("button", { name: "Cancel" }));

    fireEvent.change(list, { target: { value: "Dumbbell" } });
    const dumbbell = within(screen.getByRole("region", { name: "Dumbbell" }));
    expect(dumbbell.getByText(/^Dumbbells every 1 kg up to 10 kg, then every 2 kg/)).toBeTruthy();
    expect(dumbbell.queryByText(/one plate on each side/)).toBeNull();
    fireEvent.click(dumbbell.getByRole("button", { name: "Cancel" }));

    fireEvent.change(list, { target: { value: "Other" } });
    expect(screen.getByRole("region", { name: "Other" }).querySelector(".gym-hint")).toBeNull();
  });
});
