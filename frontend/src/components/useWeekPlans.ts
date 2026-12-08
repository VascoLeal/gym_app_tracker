import { useEffect, useState } from "react";
import { ApiError } from "../api/client";
import { listWeekPrescriptions, type ExercisePrescription, type Mesocycle } from "../api/mesocycles";

// Every week's plans for one mesocycle, by week id, for the planning screens.
// reloadFrom(n) fetches week n and every week after it again: after a change
// to week n, the progression engine may have rebuilt all of them.
export function useWeekPlans(mesocycle: Mesocycle | null, token: string | null) {
  const [byWeek, setByWeek] = useState<Record<number, ExercisePrescription[]> | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!mesocycle || !token) return;
    let cancelled = false;
    Promise.all(mesocycle.weeks.map((w) => listWeekPrescriptions(w.id, token)))
      .then((results) => {
        if (cancelled) return;
        const map: Record<number, ExercisePrescription[]> = {};
        mesocycle.weeks.forEach((w, i) => {
          map[w.id] = results[i];
        });
        setByWeek(map);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof ApiError ? err.message : "Something went wrong.");
      });
    return () => {
      cancelled = true;
    };
  }, [mesocycle, token]);

  async function reloadFrom(weekNumber: number) {
    if (!mesocycle || !token) return;
    const affected = mesocycle.weeks.filter((w) => w.week_number >= weekNumber);
    const results = await Promise.all(affected.map((w) => listWeekPrescriptions(w.id, token)));
    setByWeek((previous) => {
      const next = { ...previous };
      affected.forEach((w, i) => {
        next[w.id] = results[i];
      });
      return next;
    });
  }

  return { byWeek, error, reloadFrom };
}

// One exercise slot's plan for one week, if it has one.
export function planFor(
  byWeek: Record<number, ExercisePrescription[]>,
  weekId: number,
  slotId: number
): ExercisePrescription | undefined {
  return byWeek[weekId]?.find((p) => p.template_exercise_id === slotId);
}
