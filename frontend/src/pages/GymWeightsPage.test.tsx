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

const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status });

// Lists the three on GET; answers every write with `reply`, and records it.
function serve(reply: (method: string, body: unknown) => Response = () => json(BARBELL)) {
  const writes: { method: string; url: string; body: unknown }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      if (method === "GET") return json([BARBELL, DUMBBELL, CABLE]);
      const body = init?.body ? JSON.parse(String(init.body)) : null;
      // The path only: the server's address comes from .env.
      writes.push({ method, url: url.replace(/^https?:\/\/[^/]+/, ""), body });
      return reply(method, body);
    })
  );
  return writes;
}

async function openCard(name: string) {
  render(<GymWeightsPage onDone={() => {}} />);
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

  it("lists each type of equipment with its tiers, first weights and whose they are", async () => {
    serve();
    render(<GymWeightsPage onDone={() => {}} />);

    const dumbbell = within(await screen.findByRole("region", { name: "Dumbbell" }));
    expect(dumbbell.getByText("Default")).toBeTruthy();
    expect(dumbbell.getByText("From 1 kg, every 1 kg")).toBeTruthy();
    expect(dumbbell.getByText("1, 2, 3 … 9")).toBeTruthy();
    expect(dumbbell.getByText("From 10 kg, every 2.5 kg")).toBeTruthy();
    expect(dumbbell.getByText("10, 12.5, 15 …")).toBeTruthy();

    const cable = within(screen.getByRole("region", { name: "Cable Machine" }));
    expect(cable.getByText("Your gym")).toBeTruthy();
    expect(cable.getByText("1.25, 2.5, 3.75 …")).toBeTruthy();
  });

  it("saves your gym's dumbbells, taking a comma as the decimal mark", async () => {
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
    const card = await openCard("Dumbbell");

    fireEvent.change(tierBox(card, 2, "Every (kg)"), { target: { value: "2" } });
    fireEvent.click(card.getByRole("button", { name: "+ Add a tier" }));
    fireEvent.change(tierBox(card, 3, "From (kg)"), { target: { value: "20" } });
    fireEvent.change(tierBox(card, 3, "Every (kg)"), { target: { value: "2,5" } });
    fireEvent.click(card.getByRole("button", { name: "Save" }));

    expect(await card.findByText("Your gym")).toBeTruthy();
    expect(card.getByText("10, 12, 14 … 18")).toBeTruthy();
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
    const writes = serve(() => json({ ...DUMBBELL, tiers: [DUMBBELL.tiers[0]] }));
    const card = await openCard("Dumbbell");

    fireEvent.click(card.getByRole("button", { name: "Remove tier 2" }));
    fireEvent.click(card.getByRole("button", { name: "Save" }));

    await card.findByRole("button", { name: "Edit Dumbbell" });
    expect(writes[0].body).toEqual({ tiers: [{ from_weight: 1, step: 1 }] });
  });

  it("encodes equipment names with spaces", async () => {
    const writes = serve(() => json(CABLE));
    const card = await openCard("Cable Machine");

    fireEvent.click(card.getByRole("button", { name: "Save" }));

    await card.findByRole("button", { name: "Edit Cable Machine" });
    expect(writes[0].url).toBe("/gym-weights/Cable%20Machine");
  });

  it("waits until every box holds a number before saving", async () => {
    serve();
    const card = await openCard("Barbell");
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
    const card = await openCard("Barbell");

    fireEvent.change(tierBox(card, 1, "Every (kg)"), { target: { value: "0.1" } });
    fireEvent.click(card.getByRole("button", { name: "Save" }));

    expect(await card.findByText("Steps must be at least 0.25 kg.")).toBeTruthy();
    expect(card.getByRole("button", { name: "Save" })).toBeTruthy();
  });

  it("goes back to the default only after asking", async () => {
    const writes = serve(() =>
      json({
        equipment_name: "Cable Machine",
        is_default: true,
        tiers: [{ from_weight: 2.5, step: 2.5, sample: [2.5, 5, 7.5, null] }],
      })
    );
    const card = await openCard("Cable Machine");

    fireEvent.click(card.getByRole("button", { name: "Use the default" }));
    expect(writes).toEqual([]);
    fireEvent.click(card.getByRole("button", { name: "Keep mine" }));
    fireEvent.click(card.getByRole("button", { name: "Use the default" }));
    const dialog = within(card.getByRole("alertdialog"));
    fireEvent.click(dialog.getByRole("button", { name: "Use the default" }));

    expect(await card.findByText("Default")).toBeTruthy();
    expect(card.getByText("2.5, 5, 7.5 …")).toBeTruthy();
    expect(writes).toEqual([{ method: "DELETE", url: "/gym-weights/Cable%20Machine", body: null }]);
  });

  it("offers no way back to the default when it's already the default", async () => {
    serve();
    const card = await openCard("Barbell");
    expect(card.queryByRole("button", { name: "Use the default" })).toBeNull();
  });

  it("Cancel discards the changes, and one card is edited at a time", async () => {
    const writes = serve();
    const card = await openCard("Barbell");

    expect(
      (screen.getByRole("button", { name: "Edit Dumbbell" }) as HTMLButtonElement).disabled
    ).toBe(true);
    fireEvent.change(tierBox(card, 1, "From (kg)"), { target: { value: "20" } });
    fireEvent.click(card.getByRole("button", { name: "Cancel" }));

    expect(card.getByText("From 5 kg, every 5 kg")).toBeTruthy();
    expect(
      (screen.getByRole("button", { name: "Edit Dumbbell" }) as HTMLButtonElement).disabled
    ).toBe(false);
    expect(writes).toEqual([]);
  });
});
