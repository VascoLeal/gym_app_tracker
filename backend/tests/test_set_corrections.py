"""Correcting a logged set (N1, A3): changing or removing it during a
workout, or after it while its mesocycle is active, and logging a set
forgotten before Complete. A change to a completed workout reruns the engine
for that exercise, so the weeks after it come out as if the right numbers
had been logged first."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.main import app
from app.infrastructure.database import Base, get_db
from app.infrastructure.seed_data import seed

ABANDONED = "This workout was abandoned, so its sets can't be changed."
ENDED = "This mesocycle has ended, so its workouts can't be changed."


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
    yield TestClient(app)
    app.dependency_overrides.clear()


def _login(client, email):
    credentials = {"email": email, "password": "correct-horse-battery"}
    client.post("/auth/register", json=credentials)
    token = client.post("/auth/login", json=credentials).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


class Bench:
    """One athlete's 4-week block: one day of bench press, week 1 at
    3 × 100 kg for 8–10 reps, started. The engine previews weeks 2–4 at
    105, 110 and 115."""

    def __init__(self, client):
        self.client = client
        self.headers = _login(client, "lifter@example.com")
        bench = next(
            e["id"] for e in client.get("/exercises", headers=self.headers).json()
            if e["name"] == "Barbell Bench Press"
        )
        draft = client.post(
            "/mesocycles",
            json={
                "name": "Block", "number_of_weeks": 4, "final_week_strategy": "normal",
                "workout_templates": [{"name": "Push A", "order_in_split": 1, "exercise_ids": [bench]}],
            },
            headers=self.headers,
        ).json()
        self.id = draft["id"]
        self.slot = draft["workout_templates"][0]["exercises"][0]["id"]
        self.weeks = {w["week_number"]: w["id"] for w in draft["weeks"]}
        working = {"set_type": "straight_set", "tempo": "normal",
                   "rep_range_min": 8, "rep_range_max": 10, "target_weight": 100}
        response = client.post(
            f"/template-exercises/{self.slot}/prescriptions",
            json={"week_id": self.weeks[1], "sets": [working] * 3},
            headers=self.headers,
        )
        assert response.status_code == 201, response.text
        assert client.post(f"/mesocycles/{self.id}/start", headers=self.headers).status_code == 200

    def plan(self, week):
        plans = self.client.get(f"/weeks/{self.weeks[week]}/prescriptions", headers=self.headers).json()
        return next(p for p in plans if p["template_exercise_id"] == self.slot)

    def weights(self, week):
        return [s["target_weight"] for s in self.plan(week)["sets"]]

    def start(self):
        response = self.client.post(f"/mesocycles/{self.id}/sessions/start", headers=self.headers)
        assert response.status_code == 201, response.text
        return response.json()

    def log(self, session, index, reps=10, rpe=7.0, weight=None, headers=None):
        """Logs planned set `index` (0-based) of the session's exercise, at its
        target weight unless one is given."""
        exercise = session["performed_exercises"][0]
        planned = exercise["prescribed_sets"][index]
        return self.client.post(
            f"/performed-exercises/{exercise['id']}/sets",
            json={"set_prescription_id": planned["id"], "actual_reps": reps, "actual_rpe": rpe,
                  "actual_weight": planned["target_weight"] if weight is None else weight},
            headers=headers or self.headers,
        )

    def logged(self, session):
        """The session's logged sets, as the API returns them now."""
        detail = self.client.get(f"/workout-sessions/{session['id']}", headers=self.headers).json()
        return detail["performed_exercises"][0]["performed_sets"]

    def correct(self, logged_id, headers=None, **values):
        return self.client.put(
            f"/set-performances/{logged_id}", json=values, headers=headers or self.headers
        )

    def remove(self, logged_id, headers=None):
        return self.client.delete(f"/set-performances/{logged_id}", headers=headers or self.headers)

    def complete(self, session):
        response = self.client.post(f"/workout-sessions/{session['id']}/complete", headers=self.headers)
        assert response.status_code == 200, response.text

    def train(self, reps=10, rpe=7.0):
        """The next workout, every set at its target weight."""
        session = self.start()
        for index in range(3):
            assert self.log(session, index, reps=reps, rpe=rpe).status_code == 201
        self.complete(session)
        return session


@pytest.fixture()
def block(client):
    return Bench(client)


def _broken_engine(db, *args, **kwargs):
    # Fails after the change has reached the database, as a real failure
    # partway through the engine would.
    db.flush()
    raise RuntimeError("engine failure")


# --- During a workout ---


def test_a_set_can_be_corrected_during_a_workout(block):
    session = block.start()
    logged = block.log(session, 0, reps=9, rpe=8).json()

    response = block.correct(logged["id"], actual_weight=102.5, actual_reps=10, actual_rpe=7.5, notes="Paused")
    assert response.status_code == 200, response.text
    assert block.logged(session) == [{
        "id": logged["id"], "set_prescription_id": logged["set_prescription_id"],
        "set_number": logged["set_number"],
        "actual_weight": 102.5, "actual_reps": 10, "actual_rpe": 7.5, "notes": "Paused",
    }]


def test_a_set_can_be_removed_during_a_workout_and_logged_again(block):
    session = block.start()
    logged = block.log(session, 0).json()

    assert block.remove(logged["id"]).status_code == 204
    assert block.logged(session) == []
    assert block.log(session, 0).status_code == 201


def test_changes_during_a_workout_wait_for_complete_to_run_the_engine(block, monkeypatch):
    session = block.start()
    first = block.log(session, 0).json()
    second = block.log(session, 1).json()

    monkeypatch.setattr("app.application.session_service.replan_slots", _broken_engine)
    assert block.correct(first["id"], actual_weight=100, actual_reps=8, actual_rpe=8).status_code == 200
    assert block.remove(second["id"]).status_code == 204


# --- After a workout, while the mesocycle is active ---


def test_correcting_a_completed_workout_reruns_the_engine(block):
    session = block.train(reps=7, rpe=9)  # short of 8 reps
    assert block.weights(2) == [95.0] * 3

    for logged in block.logged(session):
        response = block.correct(logged["id"], actual_weight=100, actual_reps=10, actual_rpe=7)
        assert response.status_code == 200, response.text

    week_2 = block.plan(2)
    assert [s["target_weight"] for s in week_2["sets"]] == [105.0] * 3
    assert week_2["source"] == "adjusted"
    assert week_2["reason"].startswith("Increased: you hit the top of the rep range")
    assert block.weights(3) == [110.0] * 3  # projected from the corrected week 2


def test_removing_a_set_from_a_completed_workout_holds_the_next_week(block):
    session = block.train(reps=10, rpe=7)
    assert block.weights(2) == [105.0] * 3

    assert block.remove(block.logged(session)[2]["id"]).status_code == 204

    week_2 = block.plan(2)
    assert [s["target_weight"] for s in week_2["sets"]] == [100.0] * 3
    assert week_2["reason"] == "Held: 1 of 3 working sets wasn't logged, so there isn't enough to judge."


def test_a_forgotten_set_can_be_logged_into_a_completed_workout(block):
    session = block.start()
    for index in (0, 1):
        assert block.log(session, index).status_code == 201
    block.complete(session)
    assert block.weights(2) == [100.0] * 3  # held: set 3 wasn't logged

    late = block.log(session, 2)
    assert late.status_code == 201, late.text
    assert block.weights(2) == [105.0] * 3


def test_a_week_already_trained_stays_as_it_was(block):
    first = block.train(reps=10, rpe=7)
    block.train(reps=10, rpe=7)  # week 2, at 105
    assert block.weights(3) == [110.0] * 3

    for logged in block.logged(first):
        assert block.correct(logged["id"], actual_weight=100, actual_reps=7, actual_rpe=9).status_code == 200

    # Week 2 was trained at its plan, and week 3 is built from that workout.
    assert block.weights(2) == [105.0] * 3
    assert block.weights(3) == [110.0] * 3


@pytest.mark.parametrize("change", ["correct", "remove", "log"])
def test_if_the_engine_fails_a_change_to_a_completed_workout_is_not_saved(block, monkeypatch, change):
    session = block.start()
    for index in (0, 1):
        assert block.log(session, index).status_code == 201
    block.complete(session)
    before = block.logged(session)

    monkeypatch.setattr("app.application.session_service.replan_slots", _broken_engine)
    with pytest.raises(RuntimeError):
        if change == "correct":
            block.correct(before[0]["id"], actual_weight=100, actual_reps=8, actual_rpe=9)
        elif change == "remove":
            block.remove(before[0]["id"])
        else:
            block.log(session, 2)
    monkeypatch.undo()

    assert block.logged(session) == before
    assert block.weights(2) == [100.0] * 3


# --- Refused ---


def test_an_abandoned_workout_cannot_be_changed(block):
    session = block.start()
    logged = block.log(session, 0).json()
    block.client.post(f"/workout-sessions/{session['id']}/abandon", headers=block.headers)

    for response in (
        block.correct(logged["id"], actual_weight=100, actual_reps=8, actual_rpe=8),
        block.remove(logged["id"]),
        block.log(session, 1),
    ):
        assert response.status_code == 409
        assert response.json()["detail"] == ABANDONED
    assert block.logged(session) == [logged]


def test_a_finished_mesocycles_workouts_cannot_be_changed(block):
    session = block.start()
    for index in (0, 1):
        assert block.log(session, index).status_code == 201
    block.complete(session)
    before = block.logged(session)
    stopped = block.client.post(
        f"/mesocycles/{block.id}/stop", json={"keep_as_history": True}, headers=block.headers
    )
    assert stopped.status_code == 204

    for response in (
        block.correct(before[0]["id"], actual_weight=100, actual_reps=8, actual_rpe=8),
        block.remove(before[0]["id"]),
        block.log(session, 2),
    ):
        assert response.status_code == 409
        assert response.json()["detail"] == ENDED
    assert block.logged(session) == before


def test_another_athletes_logged_set_is_not_found(client, block):
    session = block.start()
    logged = block.log(session, 0).json()
    stranger = _login(client, "someone-else@example.com")

    for response in (
        block.correct(logged["id"], headers=stranger, actual_weight=1, actual_reps=1, actual_rpe=1),
        block.remove(logged["id"], headers=stranger),
        block.correct(999_999, actual_weight=1, actual_reps=1, actual_rpe=1),
        block.remove(999_999),
    ):
        assert response.status_code == 404
        assert response.json()["detail"] == "Logged set not found."
    assert block.logged(session) == [logged]


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("actual_rpe", 85, "RPE goes from 1 to 10."),
        ("actual_rpe", 0.5, "RPE goes from 1 to 10."),
        ("actual_reps", 101, "Reps must be between 0 and 100."),
        ("actual_reps", -1, "Reps must be between 0 and 100."),
        ("actual_weight", -2.5, "A weight must be between 0 and 1000 kg."),
        ("actual_weight", 1000.5, "A weight must be between 0 and 1000 kg."),
    ],
)
def test_a_correction_out_of_range_is_refused_in_words(block, field, value, message):
    session = block.start()
    logged = block.log(session, 0).json()

    values = {"actual_weight": 100, "actual_reps": 10, "actual_rpe": 7, field: value}
    response = block.correct(logged["id"], **values)
    assert response.status_code == 422
    assert response.json()["detail"] == message
    assert block.logged(session) == [logged]


def test_a_correction_replaces_every_value(block):
    session = block.start()
    logged = block.log(session, 0, reps=10, rpe=7).json()

    once = block.correct(logged["id"], actual_reps=10).json()
    twice = block.correct(logged["id"], actual_reps=10).json()
    assert once == twice
    assert (once["actual_weight"], once["actual_rpe"], once["notes"]) == (None, None, None)
