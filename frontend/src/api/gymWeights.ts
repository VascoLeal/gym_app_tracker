import { apiFetch } from "./client";

// Mirrors app/api/schemas.py: GymWeightsResponse and GymWeightTierResponse.
export interface GymWeightTier {
  from_weight: number;
  step: number;
  // The tier's first weights, worked out by the server; null marks weights
  // left out, shown as "…".
  sample: (number | null)[];
}

export interface GymWeights {
  equipment_name: string;
  is_default: boolean;
  tiers: GymWeightTier[];
}

export interface GymWeightTierInput {
  from_weight: number;
  step: number;
}

// Equipment names can contain spaces ("Cable Machine").
function equipmentPath(equipmentName: string): string {
  return `/gym-weights/${encodeURIComponent(equipmentName)}`;
}

export function listGymWeights(token: string): Promise<GymWeights[]> {
  return apiFetch<GymWeights[]>("/gym-weights", { token });
}

export function saveGymWeights(
  equipmentName: string,
  tiers: GymWeightTierInput[],
  token: string
): Promise<GymWeights> {
  return apiFetch<GymWeights>(equipmentPath(equipmentName), {
    method: "PUT",
    body: { tiers },
    token,
  });
}

// Back to the default ladder; returns it.
export function resetGymWeights(equipmentName: string, token: string): Promise<GymWeights> {
  return apiFetch<GymWeights>(equipmentPath(equipmentName), { method: "DELETE", token });
}
