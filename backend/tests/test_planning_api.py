"""The API behind the planning screens (M4c): saving a week's sets in one
request, the lock flag on each week's plan, and the plan's reason on the
workout page. The engine's own rules are tested in test_progression.py and
test_progression_integration.py."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.main import app
from app.application import mesocycle_service
from app.infrastructure.database import Base, get_db
from app.infrastructure.seed_data import seed

BENCH = "Barbell Bench Press"
PULLDOWN = "Lat Pulldown"


@pytest.fixture()
def client():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    # SQLite applies ON DELETE rules only with foreign keys switched on. One
    # test below relies on one: a logged set whose planned set is removed
    # keeps its row, unlinked, as Postgres does in production.
    @event.listens_for(engine, "connect")
    def _foreign_keys_on(dbapi_connection, _record):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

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
    client.post("/auth/register", json={"email": email, "password": "correct-horse-battery"})
    token = client.post(
        "/auth/login", json={"email": email, "password": "correct-horse-battery"}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def athlete(client):
    return _login(client, "lifter@example.com")


def a_set(weight, lo=8, hi=10, set_type="straight_set", set_id=None):
    planned = {"set_type": set_type, "tempo": "normal", "rep_range_min": lo,
               "rep_range_max": hi, "target_weight": weight}
    if set_id is not None:
        planned["id"] = set_id
    return planned


class Block:
    """One athlete's mesocycle, driven through the API."""

    def __init__(self, client, headers, days=(("Push", [BENCH]),), weeks=4):
        self.client, self.headers = client, headers
        exercise_ids = {e["name"]: e["id"] for e in client.get("/exercises").json()}
        response = client.post(
            "/mesocycles",
            json={
                "name": "Block", "number_of_weeks": weeks, "final_week_strategy": "normal",
                "workout_templates": [
                    {"name": name, "order_in_split": i,
                     "exercise_ids": [exercise_ids[e] for e in exercises]}
                    for i, (name, exercises) in enumerate(days, start=1)
                ],
            },
            headers=headers,
        )
        assert response.status_code == 201, response.text
        self.data = response.json()
        self.id = self.data["id"]

    def slot(self, day=0):
        return self.data["workout_templates"][day]["exercises"][0]["id"]

    def week_id(self, number):
        return next(w["id"] for w in self.data["weeks"] if w["week_number"] == number)

    def plans(self, number):
        response = self.client.get(f"/weeks/{self.week_id(number)}/prescriptions", headers=self.headers)
        assert response.status_code == 200, response.text
        return response.json()

    def plan(self, number, day=0):
        return next(p for p in self.plans(number) if p["template_exercise_id"] == self.slot(day))

    def weights(self, number, day=0):
        return [s["target_weight"] for s in self.plan(number, day)["sets"]]

    def plan_week_1(self, *weights, day=0):
        response = self.client.post(
            f"/template-exercises/{self.slot(day)}/prescriptions",
            json={"week_id": self.week_id(1), "sets": [a_set(w) for w in weights]},
            headers=self.headers,
        )
        assert response.status_code == 201, response.text

    def save(self, plan, sets, headers=None):
        return self.client.put(
            f"/exercise-prescriptions/{plan['id']}/sets",
            json={"sets": sets},
            headers=headers or self.headers,
        )

    def start(self):
        response = self.client.post(f"/mesocycles/{self.id}/start", headers=self.headers)
        assert response.status_code == 200, response.text

    def start_session(self):
        response = self.client.post(f"/mesocycles/{self.id}/sessions/start", headers=self.headers)
        assert response.status_code == 201, response.text
        return response.json()

    def train(self, reps, rpe):
        """Does the next workout: every planned set at its target."""
        self.finish(self.start_session(), reps, rpe)

    def finish(self, session, reps, rpe):
        """Logs every planned set of a workout at its target, then completes it."""
        for exercise in session["performed_exercises"]:
            for planned in exercise["prescribed_sets"]:
                response = self.client.post(
                    f"/performed-exercises/{exercise['id']}/sets",
                    json={"set_prescription_id": planned["id"], "actual_reps": reps,
                          "actual_rpe": rpe, "actual_weight": planned["target_weight"]},
                    headers=self.headers,
                )
                assert response.status_code == 201, response.text
        response = self.client.post(f"/workout-sessions/{session['id']}/complete", headers=self.headers)
        assert response.status_code == 200, response.text


@pytest.fixture()
def draft(client, athlete):
    """A 4-week draft with week 1 of bench at 3 × 100 kg; the engine previews
    weeks 2-4 at 105, 110 and 115."""
    block = Block(client, athlete)
    block.plan_week_1(100, 100, 100)
    return block


# --- Saving a week's sets ---


def test_saving_a_week_keeps_the_ids_of_the_sets_it_keeps_in_the_order_given(draft):
    week_2 = draft.plan(2)
    first, second, third = (s["id"] for s in week_2["sets"])

    response = draft.save(week_2, [
        a_set(90, set_id=first),
        a_set(95),  # new, between the two kept sets
        a_set(100, lo=6, hi=8, set_id=third),
    ])

    assert response.status_code == 200, response.text
    saved = response.json()
    assert [s["id"] for s in saved["sets"]][0::2] == [first, third]
    assert second not in [s["id"] for s in saved["sets"]]
    assert [s["set_number"] for s in saved["sets"]] == [1, 2, 3]
    assert [s["target_weight"] for s in saved["sets"]] == [90, 95, 100]
    assert (saved["sets"][2]["rep_range_min"], saved["sets"][2]["rep_range_max"]) == (6, 8)
    assert (saved["source"], saved["reason"], saved["trained"]) == ("athlete", None, False)
    # The listing agrees, in the same order.
    assert draft.weights(2) == [90, 95, 100]


def test_a_set_inserted_between_kept_sets_moves_the_ones_after_it_down(draft):
    # The planning screen's Duplicate puts the copy right after its set, so
    # every later set's number goes up by one while its id stays. Done one
    # row at a time, set 2 would become 3 while set 3 still held that number.
    week_2 = draft.plan(2)
    first, second, third = (s["id"] for s in week_2["sets"])

    response = draft.save(week_2, [
        a_set(105, set_id=first),
        a_set(105),  # the copy
        a_set(105, set_id=second),
        a_set(105, set_id=third),
    ])

    assert response.status_code == 200, response.text
    saved = response.json()["sets"]
    assert [s["set_number"] for s in saved] == [1, 2, 3, 4]
    ids = [s["id"] for s in saved]
    assert [ids[0], *ids[2:]] == [first, second, third]


def test_saving_a_week_rebuilds_the_weeks_after_it_from_it(draft):
    draft.save(draft.plan(2), [a_set(90), a_set(95), a_set(100)])

    week_3 = draft.plan(3)
    assert week_3["source"] == "projected"
    # One step up from week 2's 100 kg top set, every set moving together.
    assert draft.weights(3) == [95, 100, 105]


def test_saving_a_week_runs_the_engine_once(draft, monkeypatch):
    calls = []
    real = mesocycle_service.replan_slots
    monkeypatch.setattr(
        mesocycle_service, "replan_slots", lambda *args: calls.append(args) or real(*args)
    )
    week_2 = draft.plan(2)

    response = draft.save(week_2, [a_set(90), a_set(95), a_set(100), a_set(100)])

    assert response.status_code == 200, response.text
    assert len(calls) == 1


@pytest.mark.parametrize(
    "sets, message",
    [
        ([], "A week's plan needs at least one set."),
        ([a_set(100), a_set(100, lo=12, hi=8)], "Set 2: A rep range's lower number can't be above its upper one."),
        ([a_set(100, lo=0, hi=8)], "Set 1: Reps must be at least 1."),
        ([a_set(100, lo=8, hi=812)], "Set 1: Reps can be at most 100."),
        ([a_set(-5)], "Set 1: A weight must be between 0 and 1000 kg."),
        ([a_set(100, set_type="giant_set")], "Set 1: unknown set type 'giant_set'."),
    ],
)
def test_a_save_that_breaks_a_rule_changes_nothing_and_says_why(draft, sets, message):
    before = draft.plan(2)

    response = draft.save(before, sets)

    assert response.status_code == 422
    assert response.json()["detail"] == message
    assert draft.plan(2) == before


def test_a_save_naming_a_set_from_elsewhere_is_refused(draft):
    week_2, week_3 = draft.plan(2), draft.plan(3)
    own = week_2["sets"][0]["id"]

    from_another_week = draft.save(week_2, [a_set(100, set_id=week_3["sets"][0]["id"])])
    twice = draft.save(week_2, [a_set(100, set_id=own), a_set(100, set_id=own)])

    assert from_another_week.status_code == 409
    assert "changed after you opened it" in from_another_week.json()["detail"]
    assert twice.status_code == 409
    assert draft.plan(2) == week_2


def test_a_save_is_refused_for_trained_weeks_finished_blocks_and_other_athletes(client, draft):
    draft.start()
    draft.train(reps=10, rpe=7)
    someone_else = _login(client, "partner@example.com")

    trained = draft.save(draft.plan(1), [a_set(100)])
    not_theirs = draft.save(draft.plan(2), [a_set(100)], headers=someone_else)
    stop = client.post(f"/mesocycles/{draft.id}/stop", json={"keep_as_history": True},
                       headers=draft.headers)
    assert stop.status_code == 204, stop.text
    finished = draft.save(draft.plan(2), [a_set(100)])

    assert trained.status_code == 409
    assert not_theirs.status_code == 404
    assert finished.status_code == 409


def test_a_logged_set_whose_planned_set_is_removed_stays_as_an_extra_set(draft):
    draft.start()
    session = draft.start_session()
    bench = session["performed_exercises"][0]
    third = bench["prescribed_sets"][2]["id"]
    logged = draft.client.post(
        f"/performed-exercises/{bench['id']}/sets",
        json={"set_prescription_id": third, "actual_reps": 9, "actual_rpe": 8, "actual_weight": 100},
        headers=draft.headers,
    )
    assert logged.status_code == 201, logged.text

    # Week 1's workout is still in progress, so its plan can still change.
    week_1 = draft.plan(1)
    response = draft.save(week_1, [a_set(100, set_id=s["id"]) for s in week_1["sets"][:2]])
    assert response.status_code == 200, response.text

    reloaded = draft.client.get(f"/workout-sessions/{session['id']}", headers=draft.headers).json()
    bench = reloaded["performed_exercises"][0]
    assert len(bench["prescribed_sets"]) == 2
    assert [(s["set_prescription_id"], s["actual_reps"]) for s in bench["performed_sets"]] == [(None, 9)]


# --- The rules apply to the older routes too ---


def test_planning_a_week_with_an_unknown_set_type_is_a_422_not_a_500(client, athlete):
    block = Block(client, athlete)

    response = client.post(
        f"/template-exercises/{block.slot()}/prescriptions",
        json={"week_id": block.week_id(1), "sets": [a_set(100, set_type="giant_set")]},
        headers=athlete,
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "Set 1: unknown set type 'giant_set'."


def test_editing_one_set_checks_the_set_as_a_whole(draft):
    second = draft.plan(1)["sets"][1]

    response = draft.client.patch(
        f"/set-prescriptions/{second['id']}", json={"rep_range_min": 12}, headers=draft.headers
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "Set 2: A rep range's lower number can't be above its upper one."


# --- What the screens are told ---


def test_each_weeks_plan_says_whether_its_workout_is_done(client, athlete):
    block = Block(client, athlete, days=(("Push", [BENCH]), ("Pull", [PULLDOWN])))
    block.plan_week_1(100, day=0)
    block.plan_week_1(60, day=1)
    block.start()

    block.train(reps=10, rpe=7)  # Push, week 1
    block.start_session()  # Pull, week 1, left in progress

    assert block.plan(1, day=0)["trained"] is True
    # The same week's other day is still open, and so is a workout in progress.
    assert block.plan(1, day=1)["trained"] is False
    assert block.plan(2, day=0)["trained"] is False


def test_the_workout_page_is_told_who_set_the_targets_and_why(draft):
    draft.start()

    session = draft.start_session()
    week_1 = session["performed_exercises"][0]
    assert (week_1["plan_source"], week_1["plan_reason"]) == ("athlete", None)

    draft.finish(session, reps=10, rpe=7)
    week_2 = draft.start_session()["performed_exercises"][0]
    assert week_2["plan_source"] == "adjusted"
    assert week_2["plan_reason"].startswith("Increased: you hit the top of the rep range")
