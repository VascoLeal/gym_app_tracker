"""Rules for logging a set: into a workout in progress, or a completed one
while its mesocycle is active (test_set_corrections.py covers those changes);
each prescribed set once; values within range; and warm-up sets carry no
target RPE."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.main import app
from app.infrastructure.database import Base, get_db
from app.infrastructure.seed_data import seed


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
    credentials = {"email": "lifter@example.com", "password": "correct-horse-battery"}
    test_client.post("/auth/register", json=credentials)
    token = test_client.post("/auth/login", json=credentials).json()["access_token"]
    test_client.headers["Authorization"] = f"Bearer {token}"
    yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def session(client):
    """An in-progress session for a week 1 prescription of a warm-up set
    followed by two working sets, as returned by the API."""
    exercises = {e["name"]: e["id"] for e in client.get("/exercises").json()}
    draft = client.post(
        "/mesocycles",
        json={
            "name": "Block 1",
            "number_of_weeks": 4,
            "final_week_strategy": "normal",
            "workout_templates": [{
                "name": "Push A", "order_in_split": 1,
                "exercise_ids": [exercises["Barbell Bench Press"]],
            }],
        },
    ).json()
    slot = draft["workout_templates"][0]["exercises"][0]

    def working(weight):
        return {"set_type": "straight_set", "tempo": "normal",
                "rep_range_min": 8, "rep_range_max": 10, "target_weight": weight}

    client.post(
        f"/template-exercises/{slot['id']}/prescriptions",
        json={
            "week_id": draft["weeks"][0]["id"], "notes": "",
            "sets": [
                {"set_type": "warmup_set", "tempo": "normal",
                 "rep_range_min": 10, "rep_range_max": 10, "target_weight": 20.0},
                working(60.0),
                working(65.0),
            ],
        },
    )
    assert client.post(f"/mesocycles/{draft['id']}/start").status_code == 200
    return client.post(f"/mesocycles/{draft['id']}/sessions/start").json()


def _log(client, session, prescribed_index, **performance):
    performed_exercise = session["performed_exercises"][0]
    return client.post(
        f"/performed-exercises/{performed_exercise['id']}/sets",
        json={
            "set_prescription_id": performed_exercise["prescribed_sets"][prescribed_index]["id"],
            "actual_weight": 60.0, "actual_reps": 9, "actual_rpe": 7.0,
            **performance,
        },
    )


def test_warmup_sets_have_no_target_rpe_but_working_sets_keep_the_weeks(client, session):
    warmup, first_working, second_working = session["performed_exercises"][0]["prescribed_sets"]
    assert warmup["target_rpe"] is None
    assert first_working["target_rpe"] == 7.0
    assert second_working["target_rpe"] == 7.0


def test_a_warmup_set_can_be_logged_without_rpe(client, session):
    response = _log(client, session, 0, actual_weight=20.0, actual_reps=10, actual_rpe=None)
    assert response.status_code == 201
    assert response.json()["actual_rpe"] is None


def test_sets_can_be_logged_out_of_order_against_their_own_prescription(client, session):
    prescribed = session["performed_exercises"][0]["prescribed_sets"]

    assert _log(client, session, 2, actual_weight=65.0).status_code == 201
    assert _log(client, session, 1, actual_weight=60.0).status_code == 201

    logged = client.get(f"/workout-sessions/{session['id']}").json()
    by_prescription = {
        s["set_prescription_id"]: s["actual_weight"]
        for s in logged["performed_exercises"][0]["performed_sets"]
    }
    assert by_prescription == {prescribed[2]["id"]: 65.0, prescribed[1]["id"]: 60.0}


def test_the_same_prescribed_set_cannot_be_logged_twice(client, session):
    assert _log(client, session, 1).status_code == 201

    second = _log(client, session, 1)
    assert second.status_code == 409
    assert second.json()["detail"] == "This set has already been logged."

    logged = client.get(f"/workout-sessions/{session['id']}").json()
    assert len(logged["performed_exercises"][0]["performed_sets"]) == 1


def test_sets_cannot_be_logged_into_an_abandoned_workout(client, session):
    assert _log(client, session, 1).status_code == 201
    client.post(f"/workout-sessions/{session['id']}/abandon")

    late = _log(client, session, 2)
    assert late.status_code == 409
    assert late.json()["detail"] == "This workout was abandoned, so its sets can't be changed."


def test_a_set_forgotten_before_complete_can_still_be_logged(client, session):
    # Reverses M1's rule (2026-11-23): the engine reruns from every workout,
    # so a completed one can take a late set (decided 2026-12-08).
    assert _log(client, session, 1).status_code == 201
    client.post(f"/workout-sessions/{session['id']}/complete")

    assert _log(client, session, 2, actual_weight=65.0).status_code == 201


@pytest.mark.parametrize(
    ("performance", "message"),
    [
        ({"actual_rpe": 85}, "RPE goes from 1 to 10."),
        ({"actual_rpe": 0}, "RPE goes from 1 to 10."),
        ({"actual_reps": 812}, "Reps must be between 0 and 100."),
        ({"actual_weight": -60.0}, "A weight must be between 0 and 1000 kg."),
    ],
)
def test_a_value_out_of_range_is_refused_in_words(client, session, performance, message):
    response = _log(client, session, 1, **performance)
    assert response.status_code == 422
    assert response.json()["detail"] == message

    logged = client.get(f"/workout-sessions/{session['id']}").json()
    assert logged["performed_exercises"][0]["performed_sets"] == []


def test_the_limits_themselves_are_fine_and_so_are_partial_reps(client, session):
    assert _log(client, session, 0, actual_weight=0.0, actual_reps=0, actual_rpe=None).status_code == 201
    assert _log(client, session, 1, actual_reps=7.5, actual_rpe=10.0).status_code == 201
    assert _log(client, session, 2, actual_weight=1000.0, actual_reps=100, actual_rpe=1.0).status_code == 201


def test_a_set_logged_after_a_removal_gets_a_new_number(client, session):
    first = _log(client, session, 1).json()
    second = _log(client, session, 2).json()
    assert (first["set_number"], second["set_number"]) == (1, 2)

    assert client.delete(f"/set-performances/{first['id']}").status_code == 204
    again = _log(client, session, 1).json()
    assert again["set_number"] == 3  # not 2, which the second set still has
