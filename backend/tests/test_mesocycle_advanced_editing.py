import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.main import app
from app.infrastructure.database import Base, get_db
from app.infrastructure.seed_data import seed
from tests.planning import plan_and_start


@pytest.fixture()
def client():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = TestingSessionLocal()
    seed(db)
    db.close()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    test_client = TestClient(app)
    test_client.session_factory = TestingSessionLocal
    yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def athlete_id(client):
    client.post(
        "/auth/register",
        json={"email": "lifter@example.com", "password": "correct-horse-battery"},
    )
    login = client.post(
        "/auth/login",
        json={"email": "lifter@example.com", "password": "correct-horse-battery"},
    ).json()
    # Every subsequent request through this client now carries the token —
    # individual tests don't need to attach it themselves.
    client.headers["Authorization"] = f"Bearer {login['access_token']}"
    return login["athlete"]["id"]


@pytest.fixture()
def exercise_ids(client):
    return {e["name"]: e["id"] for e in client.get("/exercises").json()}


def _create_draft(client, exercise_ids, weeks=4, final_week_strategy="normal", days=None):
    days = days or [("Push A", ["Barbell Bench Press"])]
    return client.post(
        "/mesocycles",
        json={
            "name": "Block 1", "number_of_weeks": weeks,
            "final_week_strategy": final_week_strategy,
            "workout_templates": [
                {"name": name, "order_in_split": i,
                 "exercise_ids": [exercise_ids[e] for e in exercises]}
                for i, (name, exercises) in enumerate(days, start=1)
            ],
        },
    ).json()


def _create_and_start(client, athlete_id, exercise_ids, weeks=4, final_week_strategy="normal"):
    draft = _create_draft(client, exercise_ids, weeks, final_week_strategy)
    return plan_and_start(client, draft).json()


def _plan(client, slot_id, week_id, notes=""):
    return client.post(
        f"/template-exercises/{slot_id}/prescriptions",
        json={"week_id": week_id, "notes": notes,
              "sets": [{"set_type": "straight_set", "tempo": "normal",
                        "rep_range_min": 8, "rep_range_max": 10}]},
    )


def _run_session(client, mesocycle_id):
    session = client.post(f"/mesocycles/{mesocycle_id}/sessions/start").json()
    performed_exercise_id = session["performed_exercises"][0]["id"]
    client.post(
        f"/performed-exercises/{performed_exercise_id}/sets",
        json={"actual_weight": 60.0, "actual_reps": 9, "actual_rpe": 8.0},
    )
    return client.post(f"/workout-sessions/{session['id']}/complete").json()


# --- edit_mesocycle ---


def test_rename_mesocycle_works_even_after_started(client, athlete_id, exercise_ids):
    mesocycle = _create_and_start(client, athlete_id, exercise_ids)
    _run_session(client, mesocycle["id"])

    response = client.patch(f"/mesocycles/{mesocycle['id']}", json={"name": "New Name"})
    assert response.status_code == 200
    assert response.json()["name"] == "New Name"


def test_edit_number_of_weeks_on_a_draft_regenerates_target_rpes(
    client, athlete_id, exercise_ids
):
    draft = _create_draft(client, exercise_ids, weeks=4)

    response = client.patch(f"/mesocycles/{draft['id']}", json={"number_of_weeks": 6})
    assert response.status_code == 200
    body = response.json()
    assert len(body["weeks"]) == 6
    assert [w["is_deload"] for w in body["weeks"]] == [False] * 6  # still the "normal" final week


def test_changing_the_final_week_on_a_draft_makes_it_a_deload(client, athlete_id, exercise_ids):
    draft = _create_draft(client, exercise_ids, weeks=4)

    body = client.patch(
        f"/mesocycles/{draft['id']}", json={"final_week_strategy": "rest"}
    ).json()
    assert body["final_week_strategy"] == "rest"
    assert [w["is_deload"] for w in body["weeks"]] == [False, False, False, True]

    unknown = client.patch(f"/mesocycles/{draft['id']}", json={"final_week_strategy": "none"})
    assert unknown.status_code == 422


def test_length_and_final_week_are_locked_from_the_moment_it_starts(
    client, athlete_id, exercise_ids
):
    # Blocked as soon as it's active, before any session is logged
    # (decided 2026-11-06: shape edits are blocked after start, not confirmed).
    mesocycle = _create_and_start(client, athlete_id, exercise_ids, weeks=4)
    assert mesocycle["sessions_completed"] == 0

    assert client.patch(
        f"/mesocycles/{mesocycle['id']}", json={"number_of_weeks": 6}
    ).status_code == 409
    assert client.patch(
        f"/mesocycles/{mesocycle['id']}", json={"final_week_strategy": "rest"}
    ).status_code == 409


# --- workout template CRUD ---


def test_add_edit_reorder_and_remove_workout_template(client, athlete_id, exercise_ids):
    mesocycle = _create_draft(client, exercise_ids)

    added = client.post(
        f"/mesocycles/{mesocycle['id']}/workout-templates",
        json={"name": "Pull A", "order_in_split": 2,
              "exercise_ids": [exercise_ids["Lat Pulldown"]]},
    ).json()
    assert added["name"] == "Pull A"

    renamed = client.patch(
        f"/workout-templates/{added['id']}", json={"name": "Pull B"}
    ).json()
    assert renamed["name"] == "Pull B"

    reordered = client.patch(
        f"/workout-templates/{added['id']}/order", json={"new_position": 1}
    ).json()
    assert reordered[0]["name"] == "Pull B"

    remove_response = client.delete(f"/workout-templates/{added['id']}")
    assert remove_response.status_code == 204
    final = client.get(f"/mesocycles/{mesocycle['id']}").json()
    assert len(final["workout_templates"]) == 1


def test_training_days_and_exercises_are_locked_from_the_moment_it_starts(
    client, athlete_id, exercise_ids
):
    mesocycle = _create_and_start(client, athlete_id, exercise_ids)
    template_id = mesocycle["workout_templates"][0]["id"]
    slot_id = mesocycle["workout_templates"][0]["exercises"][0]["id"]

    assert client.post(
        f"/mesocycles/{mesocycle['id']}/workout-templates",
        json={"name": "Pull A", "order_in_split": 2,
              "exercise_ids": [exercise_ids["Lat Pulldown"]]},
    ).status_code == 409
    assert client.patch(
        f"/workout-templates/{template_id}/order", json={"new_position": 1}
    ).status_code == 409
    assert client.post(
        f"/workout-templates/{template_id}/exercises",
        json={"exercise_id": exercise_ids["Lat Pulldown"]},
    ).status_code == 409
    assert client.patch(
        f"/template-exercises/{slot_id}", json={"exercise_id": exercise_ids["Lat Pulldown"]}
    ).status_code == 409
    assert client.patch(
        f"/template-exercises/{slot_id}/order", json={"new_position": 1}
    ).status_code == 409
    assert client.delete(f"/template-exercises/{slot_id}").status_code == 409
    assert client.delete(f"/workout-templates/{template_id}").status_code == 409


def test_rename_workout_template_still_works_after_started(client, athlete_id, exercise_ids):
    mesocycle = _create_and_start(client, athlete_id, exercise_ids)
    _run_session(client, mesocycle["id"])
    template_id = mesocycle["workout_templates"][0]["id"]

    response = client.patch(f"/workout-templates/{template_id}", json={"name": "Renamed"})
    assert response.status_code == 200


# --- locked mesocycle (completed/abandoned) ---


def test_completed_mesocycle_blocks_all_mutations(client, athlete_id, exercise_ids):
    mesocycle = _create_and_start(client, athlete_id, exercise_ids, weeks=4)
    for _ in range(4):
        completed = _run_session(client, mesocycle["id"])
    assert completed["status"] == "completed"

    assert client.patch(
        f"/mesocycles/{mesocycle['id']}", json={"name": "Nope"}
    ).status_code == 409
    assert client.patch(
        f"/workout-templates/{mesocycle['workout_templates'][0]['id']}",
        json={"name": "Nope"},
    ).status_code == 409


def test_abandoned_mesocycle_blocks_mutations_too(client, athlete_id, exercise_ids):
    mesocycle = _create_and_start(client, athlete_id, exercise_ids)
    client.post(f"/mesocycles/{mesocycle['id']}/stop", json={"keep_as_history": True})

    response = client.patch(f"/mesocycles/{mesocycle['id']}", json={"name": "Nope"})
    assert response.status_code == 409


# --- week-already-trained guard ---


def test_editing_prescription_for_untrained_future_week_still_works(
    client, athlete_id, exercise_ids
):
    mesocycle = _create_and_start(client, athlete_id, exercise_ids, weeks=4)
    slot = mesocycle["workout_templates"][0]["exercises"][0]
    week_2 = mesocycle["weeks"][1]

    prescription = client.post(
        f"/template-exercises/{slot['id']}/prescriptions",
        json={"week_id": week_2["id"], "notes": "",
              "sets": [{"set_type": "straight_set", "tempo": "normal",
                        "rep_range_min": 8, "rep_range_max": 10}]},
    ).json()

    edited = client.patch(
        f"/exercise-prescriptions/{prescription['id']}", json={"notes": "updated plan"}
    )
    assert edited.status_code == 200
    assert edited.json()["notes"] == "updated plan"


def test_editing_prescription_for_already_trained_week_is_blocked(
    client, athlete_id, exercise_ids
):
    draft = _create_draft(client, exercise_ids, weeks=4)
    slot = draft["workout_templates"][0]["exercises"][0]
    prescription = _plan(client, slot["id"], draft["weeks"][0]["id"]).json()
    mesocycle = plan_and_start(client, draft).json()

    _run_session(client, mesocycle["id"])  # trains week 1

    edited = client.patch(
        f"/exercise-prescriptions/{prescription['id']}", json={"notes": "too late"}
    )
    assert edited.status_code == 409

    remove_response = client.delete(f"/exercise-prescriptions/{prescription['id']}")
    assert remove_response.status_code == 409

    set_id = prescription["sets"][0]["id"]
    assert client.patch(
        f"/set-prescriptions/{set_id}", json={"rep_range_min": 5}
    ).status_code == 409
    assert client.delete(f"/set-prescriptions/{set_id}").status_code == 409


def test_completing_one_day_locks_only_that_days_plan_for_the_week(
    client, athlete_id, exercise_ids
):
    """The lock is per exercise slot and week: finishing Push A in week 1
    must leave Pull A's week 1 plan editable until Pull A is done too."""
    draft = _create_draft(
        client, exercise_ids,
        days=[("Push A", ["Barbell Bench Press"]), ("Pull A", ["Lat Pulldown"])],
    )
    week_1_id = draft["weeks"][0]["id"]
    push_slot = draft["workout_templates"][0]["exercises"][0]
    pull_slot = draft["workout_templates"][1]["exercises"][0]
    push_plan = _plan(client, push_slot["id"], week_1_id).json()
    pull_plan = _plan(client, pull_slot["id"], week_1_id).json()
    mesocycle = plan_and_start(client, draft).json()

    _run_session(client, mesocycle["id"])  # Push A, week 1

    assert client.patch(
        f"/exercise-prescriptions/{push_plan['id']}", json={"notes": "too late"}
    ).status_code == 409
    assert client.patch(
        f"/exercise-prescriptions/{pull_plan['id']}", json={"notes": "still fine"}
    ).status_code == 200
    assert client.post(
        f"/exercise-prescriptions/{pull_plan['id']}/sets",
        json={"set_type": "straight_set", "tempo": "normal",
              "rep_range_min": 8, "rep_range_max": 10},
    ).status_code == 201

    _run_session(client, mesocycle["id"])  # Pull A, week 1

    assert client.patch(
        f"/exercise-prescriptions/{pull_plan['id']}", json={"notes": "now too late"}
    ).status_code == 409


def test_a_week_can_only_be_planned_once_per_exercise(client, athlete_id, exercise_ids):
    draft = _create_draft(client, exercise_ids)
    slot_id = draft["workout_templates"][0]["exercises"][0]["id"]
    week_1_id = draft["weeks"][0]["id"]

    assert _plan(client, slot_id, week_1_id).status_code == 201
    # A second plan for the same exercise and week was a database error (500).
    assert _plan(client, slot_id, week_1_id).status_code == 409
