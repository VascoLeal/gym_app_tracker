"""Shared test helpers for getting a mesocycle running.

Since M3 a mesocycle only starts once every exercise has a week 1 plan, so
tests that just need an active mesocycle plan week 1 with a default set
first. Tests that care about the plan's numbers add their own week 1
prescriptions before calling plan_and_start; it leaves those alone.
"""

DEFAULT_WEEK_1_SET = {
    "set_type": "straight_set",
    "tempo": "normal",
    "rep_range_min": 8,
    "rep_range_max": 10,
    "target_weight": 50.0,
}


def plan_week_1(client, mesocycle, headers=None):
    """Gives every exercise slot without a week 1 plan one default set."""
    week_1 = next(w for w in mesocycle["weeks"] if w["week_number"] == 1)
    planned = {
        p["template_exercise_id"]
        for p in client.get(f"/weeks/{week_1['id']}/prescriptions", headers=headers).json()
    }
    for template in mesocycle["workout_templates"]:
        for slot in template["exercises"]:
            if slot["id"] in planned:
                continue
            response = client.post(
                f"/template-exercises/{slot['id']}/prescriptions",
                json={"week_id": week_1["id"], "sets": [DEFAULT_WEEK_1_SET]},
                headers=headers,
            )
            assert response.status_code == 201, response.text


def plan_and_start(client, mesocycle, headers=None):
    """Plans whatever week 1 is still missing, then starts the mesocycle.
    Returns the start response, so callers can check its status code."""
    plan_week_1(client, mesocycle, headers=headers)
    return client.post(f"/mesocycles/{mesocycle['id']}/start", headers=headers)
