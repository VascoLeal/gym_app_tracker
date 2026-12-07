"""M3: creating a draft without training days, the start guards, draft order
("up next"), stopping with a workout open, and the "Week N · Day X of Y"
position fields the app shows."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.main import app
from app.infrastructure.database import Base, get_db
from app.infrastructure.seed_data import seed
from tests.planning import plan_and_start, plan_week_1

SET = {"set_type": "straight_set", "tempo": "normal", "rep_range_min": 8, "rep_range_max": 10}


@pytest.fixture()
def client():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    # Foreign keys on, so deleting a mesocycle really cascades to its sessions.
    event.listen(
        engine, "connect",
        lambda dbapi_conn, _: dbapi_conn.execute("PRAGMA foreign_keys=ON"),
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
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture()
def athlete_id(client):
    credentials = {"email": "lifter@example.com", "password": "correct-horse-battery"}
    client.post("/auth/register", json=credentials)
    login = client.post("/auth/login", json=credentials).json()
    client.headers["Authorization"] = f"Bearer {login['access_token']}"
    return login["athlete"]["id"]


@pytest.fixture()
def exercise_ids(client):
    return {e["name"]: e["id"] for e in client.get("/exercises").json()}


def _empty_draft(client, name="Block 1", weeks=4, final_week_strategy="normal"):
    """What the app's new-mesocycle form sends: no training days."""
    response = client.post(
        "/mesocycles",
        json={"name": name, "number_of_weeks": weeks, "final_week_strategy": final_week_strategy},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _add_day(client, mesocycle_id, name, exercise_ids):
    response = client.post(
        f"/mesocycles/{mesocycle_id}/workout-templates",
        json={"name": name, "order_in_split": 1, "exercise_ids": exercise_ids},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _two_day_draft(client, exercise_ids, name="Block 1"):
    draft = _empty_draft(client, name=name)
    _add_day(client, draft["id"], "Push A", [exercise_ids["Barbell Bench Press"]])
    _add_day(client, draft["id"], "Pull A", [exercise_ids["Lat Pulldown"]])
    return client.get(f"/mesocycles/{draft['id']}").json()


def _complete_next_session(client, mesocycle_id):
    session = client.post(f"/mesocycles/{mesocycle_id}/sessions/start").json()
    return client.post(f"/workout-sessions/{session['id']}/complete").json()


# --- Creating a draft (C1) ---


def test_a_draft_can_be_created_with_no_training_days(client, athlete_id):
    draft = _empty_draft(client, weeks=6, final_week_strategy="rest")

    assert draft["status"] == "draft"
    assert draft["final_week_strategy"] == "rest"
    assert draft["workout_templates"] == []
    assert len(draft["weeks"]) == 6
    assert draft["training_days_per_week"] == 0
    assert draft["current_day_number"] is None


def test_none_is_no_longer_a_final_week_strategy(client, athlete_id):
    # Renamed to "normal" in M3. An unknown name used to be a 500.
    response = client.post(
        "/mesocycles",
        json={"name": "Block 1", "number_of_weeks": 4, "final_week_strategy": "none"},
    )
    assert response.status_code == 422
    assert client.get("/me/mesocycles").json() == []


# --- Start guards (Q3) ---


def test_a_draft_without_training_days_cannot_start(client, athlete_id):
    draft = _empty_draft(client)

    response = client.post(f"/mesocycles/{draft['id']}/start")
    assert response.status_code == 409
    assert "Add at least one training day." in response.json()["detail"]
    assert client.get(f"/mesocycles/{draft['id']}").json()["status"] == "draft"


def test_start_lists_every_exercise_still_missing_a_week_1_plan(
    client, athlete_id, exercise_ids
):
    draft = _two_day_draft(client, exercise_ids)
    push_slot = draft["workout_templates"][0]["exercises"][0]
    client.post(
        f"/template-exercises/{push_slot['id']}/prescriptions",
        json={"week_id": draft["weeks"][0]["id"], "sets": [SET]},
    )

    response = client.post(f"/mesocycles/{draft['id']}/start")
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert "Plan week 1 for: Lat Pulldown (Pull A)." in detail
    assert "Barbell Bench Press" not in detail


def test_a_week_1_plan_with_every_set_removed_does_not_count(client, athlete_id, exercise_ids):
    draft = _empty_draft(client)
    _add_day(client, draft["id"], "Push A", [exercise_ids["Barbell Bench Press"]])
    draft = client.get(f"/mesocycles/{draft['id']}").json()
    slot = draft["workout_templates"][0]["exercises"][0]
    plan = client.post(
        f"/template-exercises/{slot['id']}/prescriptions",
        json={"week_id": draft["weeks"][0]["id"], "sets": [SET]},
    ).json()
    client.delete(f"/set-prescriptions/{plan['sets'][0]['id']}")

    response = client.post(f"/mesocycles/{draft['id']}/start")
    assert response.status_code == 409
    assert "Barbell Bench Press (Push A)" in response.json()["detail"]


def test_a_training_day_without_exercises_blocks_the_start(client, athlete_id, exercise_ids):
    draft = _two_day_draft(client, exercise_ids)
    plan_week_1(client, draft)
    pull_slot = draft["workout_templates"][1]["exercises"][0]
    client.delete(f"/template-exercises/{pull_slot['id']}")

    response = client.post(f"/mesocycles/{draft['id']}/start")
    assert response.status_code == 409
    assert "Pull A has no exercises." in response.json()["detail"]


def test_a_fully_planned_week_1_starts(client, athlete_id, exercise_ids):
    draft = _two_day_draft(client, exercise_ids)

    response = plan_and_start(client, draft)
    assert response.status_code == 200
    assert response.json()["status"] == "active"


# --- Draft order and "up next" (D-1) ---


def _draft_names(client):
    return [m["name"] for m in client.get("/me/mesocycles").json() if m["status"] == "draft"]


def test_new_drafts_join_the_end_of_the_list(client, athlete_id):
    for name in ("Block A", "Block B", "Block C"):
        _empty_draft(client, name=name)

    assert _draft_names(client) == ["Block A", "Block B", "Block C"]


def test_a_draft_can_be_moved_up_or_down(client, athlete_id):
    drafts = [_empty_draft(client, name=name) for name in ("Block A", "Block B", "Block C")]

    response = client.patch(f"/mesocycles/{drafts[2]['id']}/order", json={"new_position": 1})
    assert response.status_code == 200
    assert [m["name"] for m in response.json()] == ["Block C", "Block A", "Block B"]
    assert _draft_names(client) == ["Block C", "Block A", "Block B"]

    client.patch(f"/mesocycles/{drafts[2]['id']}/order", json={"new_position": 2})
    assert _draft_names(client) == ["Block A", "Block C", "Block B"]


def test_the_active_mesocycle_comes_first_and_cannot_be_reordered(
    client, athlete_id, exercise_ids
):
    _empty_draft(client, name="Block A")
    active = _two_day_draft(client, exercise_ids, name="Block B")
    plan_and_start(client, active)
    _empty_draft(client, name="Block C")

    listed = client.get("/me/mesocycles").json()
    assert [(m["name"], m["status"]) for m in listed] == [
        ("Block B", "active"), ("Block A", "draft"), ("Block C", "draft"),
    ]
    response = client.patch(f"/mesocycles/{active['id']}/order", json={"new_position": 1})
    assert response.status_code == 409


def test_deleting_a_draft_leaves_the_others_in_order(client, athlete_id):
    drafts = [_empty_draft(client, name=name) for name in ("Block A", "Block B", "Block C")]

    assert client.delete(f"/mesocycles/{drafts[0]['id']}").status_code == 204
    assert _draft_names(client) == ["Block B", "Block C"]

    client.patch(f"/mesocycles/{drafts[2]['id']}/order", json={"new_position": 1})
    assert _draft_names(client) == ["Block C", "Block B"]


# --- Stop and delete with a workout open (D-3) ---


def test_stopping_closes_the_workout_in_progress(client, athlete_id, exercise_ids):
    mesocycle = _two_day_draft(client, exercise_ids)
    plan_and_start(client, mesocycle)
    session = client.post(f"/mesocycles/{mesocycle['id']}/sessions/start").json()
    performed = session["performed_exercises"][0]

    stop = client.post(f"/mesocycles/{mesocycle['id']}/stop", json={"keep_as_history": True})
    assert stop.status_code == 204

    closed = client.get(f"/workout-sessions/{session['id']}").json()
    assert closed["status"] == "abandoned"
    # Left open, it could still be logged into and completed, counting a
    # session on a mesocycle that has already ended.
    assert client.post(
        f"/performed-exercises/{performed['id']}/sets",
        json={"set_prescription_id": performed["prescribed_sets"][0]["id"],
              "actual_weight": 50.0, "actual_reps": 9, "actual_rpe": 8.0},
    ).status_code == 409
    assert client.post(f"/workout-sessions/{session['id']}/complete").status_code == 409

    stopped = client.get(f"/mesocycles/{mesocycle['id']}").json()
    assert stopped["status"] == "abandoned"
    assert stopped["sessions_completed"] == 0
    assert stopped["in_progress_session_id"] is None


def test_deleting_an_active_mesocycle_removes_its_sessions(client, athlete_id, exercise_ids):
    mesocycle = _two_day_draft(client, exercise_ids)
    plan_and_start(client, mesocycle)
    finished = _complete_next_session(client, mesocycle["id"])
    open_session = client.post(f"/mesocycles/{mesocycle['id']}/sessions/start").json()

    response = client.post(f"/mesocycles/{mesocycle['id']}/stop", json={"keep_as_history": False})
    assert response.status_code == 204

    assert client.get(f"/mesocycles/{mesocycle['id']}").status_code == 404
    assert client.get(f"/workout-sessions/{finished['id']}").status_code == 404
    assert client.get(f"/workout-sessions/{open_session['id']}").status_code == 404


# --- "Week N · Day X of Y" (D-4) and session history (D-2) ---


def test_position_reads_week_and_day_of_the_rotation(client, athlete_id, exercise_ids):
    mesocycle = _two_day_draft(client, exercise_ids)
    started = plan_and_start(client, mesocycle).json()
    assert (started["current_week_number"], started["current_day_number"],
            started["training_days_per_week"]) == (1, 1, 2)

    _complete_next_session(client, mesocycle["id"])
    after_one = client.get(f"/mesocycles/{mesocycle['id']}").json()
    assert (after_one["current_week_number"], after_one["current_day_number"]) == (1, 2)

    _complete_next_session(client, mesocycle["id"])
    after_two = client.get(f"/mesocycles/{mesocycle['id']}").json()
    assert (after_two["current_week_number"], after_two["current_day_number"]) == (2, 1)


def test_a_session_says_which_week_and_day_it_is(client, athlete_id, exercise_ids):
    mesocycle = _two_day_draft(client, exercise_ids)
    plan_and_start(client, mesocycle)
    _complete_next_session(client, mesocycle["id"])

    session = client.post(f"/mesocycles/{mesocycle['id']}/sessions/start").json()
    assert session["week_number"] == 1
    assert session["day_number"] == 2
    assert session["training_days_per_week"] == 2
    assert session["workout_template_name"] == "Pull A"


def test_session_history_lists_every_session_oldest_first(client, athlete_id, exercise_ids):
    mesocycle = _two_day_draft(client, exercise_ids)
    plan_and_start(client, mesocycle)

    first = client.post(f"/mesocycles/{mesocycle['id']}/sessions/start").json()
    performed = first["performed_exercises"][0]
    client.post(
        f"/performed-exercises/{performed['id']}/sets",
        json={"set_prescription_id": performed["prescribed_sets"][0]["id"],
              "actual_weight": 50.0, "actual_reps": 9, "actual_rpe": 8.0},
    )
    client.post(f"/workout-sessions/{first['id']}/complete")
    second = client.post(f"/mesocycles/{mesocycle['id']}/sessions/start").json()

    history = client.get(f"/mesocycles/{mesocycle['id']}/sessions").json()
    assert history == [
        {"id": first["id"], "week_number": 1, "day_number": 1, "training_days_per_week": 2,
         "workout_template_name": "Push A", "status": "completed", "sets_logged": 1},
        {"id": second["id"], "week_number": 1, "day_number": 2, "training_days_per_week": 2,
         "workout_template_name": "Pull A", "status": "in_progress", "sets_logged": 0},
    ]


def test_session_history_of_a_draft_is_empty(client, athlete_id):
    draft = _empty_draft(client)
    assert client.get(f"/mesocycles/{draft['id']}/sessions").json() == []
    assert client.get("/mesocycles/9999/sessions").status_code == 404
