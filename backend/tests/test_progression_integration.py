"""The progression engine through the API, on a real (SQLite) database. The
ids (I1 … I13, C11 … C13, D14, D17) match the test list in
docs/progression-engine.md §12; the engine's rules themselves are unit-tested
without a database in test_progression.py."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.main import app
from app.application import progression_service
from app.domain.progression import PROJECTED_REASON
from app.infrastructure.database import Base, get_db
from app.infrastructure.mesocycle_models import ExercisePrescriptionModel, SetPrescriptionModel
from app.infrastructure.seed_data import seed
from app.infrastructure.session_models import PerformedExerciseModel

BENCH = "Barbell Bench Press"
PULLDOWN = "Lat Pulldown"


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


def _login(client, email):
    client.post("/auth/register", json={"email": email, "password": "correct-horse-battery"})
    token = client.post(
        "/auth/login", json={"email": email, "password": "correct-horse-battery"}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def athlete(client):
    return _login(client, "lifter@example.com")


@pytest.fixture()
def exercise_ids(client):
    return {e["name"]: e["id"] for e in client.get("/exercises").json()}


def sets(*weights, lo=8, hi=10, set_type="straight_set"):
    return [
        {"set_type": set_type, "tempo": "normal", "rep_range_min": lo, "rep_range_max": hi,
         "target_weight": weight}
        for weight in weights
    ]


class Block:
    """One athlete's mesocycle, driven through the API."""

    def __init__(self, client, headers, exercise_ids, days=(("Push A", [BENCH]),), weeks=4,
                 final="normal"):
        self.client, self.headers = client, headers
        response = client.post(
            "/mesocycles",
            json={
                "name": "Block", "number_of_weeks": weeks, "final_week_strategy": final,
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

    def refresh(self):
        self.data = self.client.get(f"/mesocycles/{self.id}", headers=self.headers).json()
        return self.data

    def slot(self, day=0, position=0):
        return self.data["workout_templates"][day]["exercises"][position]["id"]

    def week_id(self, number):
        return next(w["id"] for w in self.refresh()["weeks"] if w["week_number"] == number)

    def plan(self, number, slot=None):
        slot = slot or self.slot()
        plans = self.client.get(f"/weeks/{self.week_id(number)}/prescriptions", headers=self.headers).json()
        return next((p for p in plans if p["template_exercise_id"] == slot), None)

    def weights(self, number, slot=None):
        plan = self.plan(number, slot)
        return None if plan is None else [s["target_weight"] for s in plan["sets"]]

    def set_ids(self, number, slot=None):
        return [s["id"] for s in self.plan(number, slot)["sets"]]

    def plan_week_1(self, week_sets, slot=None):
        response = self.client.post(
            f"/template-exercises/{slot or self.slot()}/prescriptions",
            json={"week_id": self.week_id(1), "sets": week_sets},
            headers=self.headers,
        )
        assert response.status_code == 201, response.text
        return response.json()

    def start(self):
        response = self.client.post(f"/mesocycles/{self.id}/start", headers=self.headers)
        assert response.status_code == 200, response.text

    def start_session(self):
        response = self.client.post(f"/mesocycles/{self.id}/sessions/start", headers=self.headers)
        assert response.status_code == 201, response.text
        return response.json()

    def log_all(self, session, reps, rpe=None, weight=None):
        """Logs every planned set of every exercise, at its target unless a
        weight is given."""
        for exercise in session["performed_exercises"]:
            for planned in exercise["prescribed_sets"]:
                response = self.client.post(
                    f"/performed-exercises/{exercise['id']}/sets",
                    json={"set_prescription_id": planned["id"], "actual_reps": reps,
                          "actual_rpe": rpe,
                          "actual_weight": planned["target_weight"] if weight is None else weight},
                    headers=self.headers,
                )
                assert response.status_code == 201, response.text

    def complete(self, session):
        return self.client.post(f"/workout-sessions/{session['id']}/complete", headers=self.headers)

    def train(self, reps, rpe=None, weight=None):
        """Does the next workout: every set at the same reps and RPE."""
        session = self.start_session()
        self.log_all(session, reps, rpe, weight)
        response = self.complete(session)
        assert response.status_code == 200, response.text
        return response.json()


@pytest.fixture()
def bench_block(client, athlete, exercise_ids):
    """4 weeks, one day of bench, week 1 at 3 × 100 kg, started."""
    block = Block(client, athlete, exercise_ids)
    block.plan_week_1(sets(100, 100, 100))
    block.start()
    return block


# --- Planning ---


def test_i6_saving_week_1_on_a_draft_previews_every_later_week(client, athlete, exercise_ids):
    block = Block(client, athlete, exercise_ids)
    block.plan_week_1(sets(100, 100, 100))
    assert [block.weights(n) for n in (2, 3, 4)] == [[105.0] * 3, [110.0] * 3, [115.0] * 3]


def test_i5_prescriptions_carry_source_and_reason(bench_block):
    week_1, week_2 = bench_block.plan(1), bench_block.plan(2)
    assert (week_1["source"], week_1["reason"]) == ("athlete", None)
    assert (week_2["source"], week_2["reason"]) == ("projected", PROJECTED_REASON)

    bench_block.train(reps=10, rpe=7)
    week_2 = bench_block.plan(2)
    assert week_2["source"] == "adjusted"
    assert week_2["reason"].startswith("Increased: you hit the top of the rep range")


def test_r1_a_new_mesocycle_ramps_rpe_with_halves_up(client, athlete, exercise_ids):
    block = Block(client, athlete, exercise_ids, weeks=8, final="reduced_load")
    assert [w["target_rpe"] for w in block.data["weeks"]] == [7, 8, 8, 9, 9, 10, 10, None]


def test_strength_test_is_a_final_week_option(client, athlete, exercise_ids):
    block = Block(client, athlete, exercise_ids, final="strength_test")
    block.plan_week_1([sets(60, lo=5, hi=5, set_type="warmup_set")[0]] + sets(100, 100, 100))
    assert block.data["final_week_strategy"] == "strength_test"
    assert [w["is_deload"] for w in block.data["weeks"]] == [False] * 4
    assert block.weights(4) == [60.0, 115.0, 115.0]  # week 3 at 110, two sets one step up


# --- Completing a workout (§9, 1) ---


def test_i7_a2_regression_later_weeks_that_exist_still_adjust(bench_block):
    assert bench_block.weights(2) == [105.0] * 3  # the preview exists already
    bench_block.train(reps=7, rpe=9)  # short of 8 reps
    assert bench_block.weights(2) == [95.0] * 3
    # 5% of 95 kg is under one 5 kg step, so the preview waits a week.
    assert bench_block.weights(3) == [95.0] * 3
    assert bench_block.weights(4) == [100.0] * 3


def test_i1_completing_a_workout_reruns_only_that_days_exercises(client, athlete, exercise_ids):
    block = Block(client, athlete, exercise_ids, days=(("Push A", [BENCH]), ("Pull A", [PULLDOWN])))
    push, pull = block.slot(0), block.slot(1)
    block.plan_week_1(sets(100, 100, 100), push)
    block.plan_week_1(sets(50, 50, 50), pull)
    block.start()

    # Make Pull A's week 2 stale behind the engine's back.
    db = client.session_factory()
    for row in db.query(SetPrescriptionModel).filter(
        SetPrescriptionModel.id.in_(block.set_ids(2, pull))
    ):
        row.target_weight = 1.0
    db.commit()
    db.close()

    block.train(reps=10, rpe=7)  # Push A, week 1
    assert block.weights(2, push) == [105.0] * 3
    assert block.weights(2, pull) == [1.0] * 3  # not Pull A's day, so not rerun


def test_i1_if_the_engine_fails_the_workout_stays_in_progress(bench_block, monkeypatch):
    session = bench_block.start_session()
    bench_block.log_all(session, reps=10, rpe=7)

    def broken(*args, **kwargs):
        raise RuntimeError("engine failure")

    monkeypatch.setattr("app.application.session_service.replan_slots", broken)
    with pytest.raises(RuntimeError):
        bench_block.complete(session)
    monkeypatch.undo()

    after = bench_block.client.get(f"/workout-sessions/{session['id']}", headers=bench_block.headers).json()
    assert after["status"] == "in_progress"
    assert bench_block.refresh()["sessions_completed"] == 0
    assert bench_block.weights(2) == [105.0] * 3

    # Once the engine works again, the same workout completes normally.
    assert bench_block.complete(session).status_code == 200
    assert bench_block.weights(2) == [105.0] * 3  # increased from 100
    assert bench_block.plan(2)["source"] == "adjusted"


def test_i2_regenerated_weeks_keep_their_set_ids(bench_block):
    before = {n: bench_block.set_ids(n) for n in (2, 3, 4)}
    bench_block.train(reps=7, rpe=9)
    assert bench_block.weights(2) == [95.0] * 3
    assert {n: bench_block.set_ids(n) for n in (2, 3, 4)} == before


def test_i2_a_strength_test_deletes_only_the_sets_it_drops(client, athlete, exercise_ids):
    block = Block(client, athlete, exercise_ids, final="strength_test")
    block.plan_week_1(sets(100, 100, 100, 100))
    assert block.weights(4) == [115.0, 115.0]

    # Make week 4 a full copy of week 3 (yours), then hand it back.
    week_4 = block.plan(4)
    for planned in sets(115, 115):
        client.post(f"/exercise-prescriptions/{week_4['id']}/sets", json=planned, headers=athlete)
    full = block.set_ids(4)
    assert len(full) == 4

    response = client.post(f"/exercise-prescriptions/{week_4['id']}/reset", headers=athlete)
    assert response.status_code == 200
    # Ties go to the later sets, so the rows of sets 3 and 4 are the ones kept.
    assert [s["id"] for s in response.json()["sets"]] == full[2:]
    assert [s["set_number"] for s in response.json()["sets"]] == [1, 2]
    assert block.weights(4) == [115.0, 115.0]


def test_i9_an_abandoned_workout_changes_nothing(bench_block):
    before = bench_block.plan(2)
    session = bench_block.start_session()
    bench_block.log_all(session, reps=12, rpe=6)
    bench_block.client.post(f"/workout-sessions/{session['id']}/abandon", headers=bench_block.headers)
    assert bench_block.plan(2) == before


def test_d17_extra_sets_beyond_the_plan_are_ignored(bench_block):
    session = bench_block.start_session()
    exercise = session["performed_exercises"][0]
    # Logged first, so pairing sets by position instead of by planned set
    # would read it as a missed set.
    bench_block.client.post(
        f"/performed-exercises/{exercise['id']}/sets",
        json={"actual_reps": 2, "actual_rpe": 10, "actual_weight": 120},
        headers=bench_block.headers,
    )
    bench_block.log_all(session, reps=10, rpe=7)
    assert bench_block.complete(session).status_code == 200
    assert bench_block.weights(2) == [105.0] * 3  # still an increase


def test_d14_a_swapped_exercise_holds(client, bench_block, exercise_ids):
    session = bench_block.start_session()
    bench_block.log_all(session, reps=12, rpe=6, weight=60)

    db = client.session_factory()
    row = db.get(PerformedExerciseModel, session["performed_exercises"][0]["id"])
    row.exercise_id = exercise_ids["Incline Barbell Bench Press"]  # no API for swaps yet
    db.commit()
    db.close()

    bench_block.complete(session)
    week_2 = bench_block.plan(2)
    assert [s["target_weight"] for s in week_2["sets"]] == [100.0] * 3
    assert week_2["reason"] == "Held: you did Incline Barbell Bench Press instead, so these numbers stay."


def test_c11_a_rest_final_week_has_no_plan_and_the_block_ends_after_week_3(
    client, athlete, exercise_ids
):
    block = Block(client, athlete, exercise_ids, final="rest")
    block.plan_week_1(sets(100, 100, 100))
    block.start()
    assert block.plan(4) is None
    for _ in range(3):
        block.train(reps=10, rpe=8)
    assert block.refresh()["status"] == "completed"
    assert block.plan(4) is None


def test_c13_each_slot_has_its_own_chain(client, athlete, exercise_ids):
    block = Block(client, athlete, exercise_ids, days=(("Day A", [BENCH]), ("Day B", [BENCH])))
    day_a, day_b = block.slot(0), block.slot(1)
    block.plan_week_1(sets(100, 100, 100), day_a)
    block.plan_week_1(sets(80, 80, 80), day_b)
    block.start()
    assert block.weights(2, day_b) == [80.0] * 3  # 5% of 80 is under one 5 kg step

    block.train(reps=10, rpe=7)  # Day A: an increase
    assert block.weights(2, day_a) == [105.0] * 3
    assert block.weights(2, day_b) == [80.0] * 3

    block.train(reps=7, rpe=9)  # Day B: a decrease
    assert block.weights(2, day_b) == [75.0] * 3
    assert block.weights(2, day_a) == [105.0] * 3


# --- The athlete's own weeks (§8) ---


def test_i3_saving_a_set_makes_the_week_yours_and_notes_dont(bench_block):
    client, headers = bench_block.client, bench_block.headers
    week_3 = bench_block.plan(3)
    client.patch(f"/exercise-prescriptions/{week_3['id']}", json={"notes": "felt good"}, headers=headers)
    assert bench_block.plan(3)["source"] == "projected"

    client.patch(f"/set-prescriptions/{week_3['sets'][0]['id']}", json={"target_weight": 120}, headers=headers)
    week_3 = bench_block.plan(3)
    assert (week_3["source"], week_3["reason"], week_3["notes"]) == ("athlete", None, "felt good")
    assert [s["target_weight"] for s in week_3["sets"]] == [120.0, 110.0, 110.0]
    assert bench_block.weights(4) == [125.0, 115.0, 115.0]  # built from yours


@pytest.mark.parametrize("change", ["add", "remove"])
def test_i3_adding_or_removing_a_set_makes_the_week_yours(bench_block, change):
    client, headers = bench_block.client, bench_block.headers
    week_2 = bench_block.plan(2)
    if change == "add":
        client.post(f"/exercise-prescriptions/{week_2['id']}/sets", json=sets(105)[0], headers=headers)
    else:
        client.delete(f"/set-prescriptions/{week_2['sets'][-1]['id']}", headers=headers)
    assert bench_block.plan(2)["source"] == "athlete"
    assert len(bench_block.weights(4)) == len(bench_block.weights(2))  # later weeks follow its sets


def test_i4_reset_to_auto_recomputes_the_week(bench_block):
    client, headers = bench_block.client, bench_block.headers
    week_3 = bench_block.plan(3)
    for planned in week_3["sets"]:
        client.patch(f"/set-prescriptions/{planned['id']}", json={"target_weight": 150}, headers=headers)
    assert bench_block.weights(4) == [155.0] * 3

    response = client.post(f"/exercise-prescriptions/{week_3['id']}/reset", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert (body["source"], body["reason"]) == ("projected", PROJECTED_REASON)
    assert [s["target_weight"] for s in body["sets"]] == [110.0] * 3
    assert [s["id"] for s in body["sets"]] == [s["id"] for s in week_3["sets"]]
    assert bench_block.weights(4) == [115.0] * 3


def test_i4_reset_refuses_week_1_trained_weeks_and_other_athletes(client, bench_block):
    headers = bench_block.headers
    week_1, week_2 = bench_block.plan(1), bench_block.plan(2)
    assert client.post(f"/exercise-prescriptions/{week_1['id']}/reset", headers=headers).status_code == 409

    stranger = _login(client, "someone-else@example.com")
    assert client.post(f"/exercise-prescriptions/{week_2['id']}/reset", headers=stranger).status_code == 404

    bench_block.train(reps=10, rpe=7)
    bench_block.train(reps=10, rpe=8)  # week 2 is now trained
    assert client.post(f"/exercise-prescriptions/{week_2['id']}/reset", headers=headers).status_code == 409


def test_removing_a_later_weeks_plan_hands_it_back(bench_block):
    client, headers = bench_block.client, bench_block.headers
    week_3 = bench_block.plan(3)
    client.patch(f"/set-prescriptions/{week_3['sets'][0]['id']}", json={"target_weight": 150}, headers=headers)
    assert client.delete(f"/exercise-prescriptions/{week_3['id']}", headers=headers).status_code == 204
    week_3 = bench_block.plan(3)
    assert (week_3["source"], [s["target_weight"] for s in week_3["sets"]]) == ("projected", [110.0] * 3)


def test_c8_removing_week_1_on_a_draft_removes_the_engines_weeks(client, athlete, exercise_ids):
    block = Block(client, athlete, exercise_ids)
    week_1 = block.plan_week_1(sets(100, 100, 100))
    week_3 = block.plan(3)
    client.patch(f"/set-prescriptions/{week_3['sets'][0]['id']}", json={"target_weight": 120}, headers=athlete)

    client.delete(f"/exercise-prescriptions/{week_1['id']}", headers=athlete)
    assert block.plan(2) is None
    assert block.weights(3) == [120.0, 110.0, 110.0]  # yours, so it stays
    assert block.weights(4) == [125.0, 115.0, 115.0]  # still built from week 3


# --- Other triggers (§9) ---


def test_c12_changing_a_drafts_length_or_final_week_replans_it(client, athlete, exercise_ids):
    block = Block(client, athlete, exercise_ids, days=(("Push A", [BENCH]), ("Pull A", [PULLDOWN])))
    block.plan_week_1(sets(100, 100, 100), block.slot(0))
    block.plan_week_1(sets(50, 50, 50), block.slot(1))

    client.patch(f"/mesocycles/{block.id}", json={"number_of_weeks": 6, "final_week_strategy": "reduced_load"},
                 headers=athlete)
    assert [block.weights(n, block.slot(0))[0] for n in range(2, 7)] == [105.0, 110.0, 115.0, 120.0, 60.0]
    # A cable machine: 2.5 kg steps, and 5% of 50 kg is exactly one.
    assert [block.weights(n, block.slot(1))[0] for n in range(2, 7)] == [52.5, 55.0, 57.5, 60.0, 30.0]

    client.patch(f"/mesocycles/{block.id}", json={"final_week_strategy": "strength_test"}, headers=athlete)
    assert block.weights(6, block.slot(0)) == [125.0, 125.0]


def test_i13_changing_gym_weights_replans_the_engines_weeks(client, athlete, exercise_ids):
    block = Block(client, athlete, exercise_ids, weeks=5)
    block.plan_week_1(sets(100, 100, 100))
    block.start()
    block.train(reps=10, rpe=7)  # week 1 trained: week 2 adjusted to 105
    week_4 = block.plan(4)
    client.patch(f"/set-prescriptions/{week_4['sets'][0]['id']}", json={"target_weight": 113},
                 headers=athlete)  # yours, and off every ladder
    before = {n: block.weights(n) for n in (1, 2, 3, 4, 5)}
    assert before[5] == [115.0, 120.0, 120.0]  # 113 rounds down to 110 first

    other = _login(client, "friend@example.com")
    other_block = Block(client, other, exercise_ids)
    other_block.plan_week_1(sets(100, 100, 100))

    response = client.put(
        "/gym-weights/Barbell", json={"tiers": [{"from_weight": 5, "step": 2.5}]}, headers=athlete
    )
    assert response.status_code == 200
    assert block.weights(1) == before[1]  # trained
    assert block.weights(2) == [102.5] * 3  # one 2.5 kg step above the 100 lifted
    assert block.weights(3) == [105.0] * 3
    assert block.weights(4) == before[4]  # yours
    assert block.weights(5) == [115.0, 117.5, 117.5]
    assert other_block.weights(2) == [105.0] * 3  # someone else's gym

    client.delete("/gym-weights/Barbell", headers=athlete)
    assert block.weights(2) == before[2]
    assert block.weights(5) == before[5]


def test_a_library_exercise_changing_equipment_replans_it(client, athlete, exercise_ids):
    block = Block(client, athlete, exercise_ids)
    block.plan_week_1(sets(100, 100, 100))
    assert block.weights(2) == [105.0] * 3

    bench = client.get(f"/exercises/{exercise_ids[BENCH]}").json()
    response = client.patch(
        f"/exercises/{bench['id']}",
        json={
            "name": bench["name"], "description": bench["description"],
            "equipment_name": "Dumbbell", "movement_category": bench["movement_category"],
            "exercise_type": bench["exercise_type"], "notes": bench["notes"],
            "muscles": bench["muscles"],
        },
        headers=athlete,
    )
    assert response.status_code == 200, response.text
    # Dumbbells go up 2.5 kg at a time above 10 kg.
    assert [block.weights(n)[0] for n in (2, 3, 4)] == [102.5, 105.0, 107.5]


# --- The deploy step (§10) ---


def test_i8_replan_takes_over_weeks_handed_to_the_engine_and_is_idempotent(
    client, athlete, exercise_ids
):
    block = Block(client, athlete, exercise_ids)
    block.plan_week_1(sets(100, 100, 100))
    week_3_ids = block.set_ids(3)

    # What the migration leaves: weeks typed by hand, handed to the engine
    # but not yet recomputed.
    db = client.session_factory()
    for row in db.query(ExercisePrescriptionModel).filter(
        ExercisePrescriptionModel.week_id.in_([block.week_id(n) for n in (2, 3, 4)])
    ):
        row.source = "projected"
        row.reason = None
        for s in row.sets:
            s.target_weight = 100.0
    db.commit()

    first = progression_service.replan_all(db)
    second = progression_service.replan_all(db)
    db.close()

    assert first.weeks_changed == 3
    assert second.weeks_changed == 0
    assert [block.weights(n)[0] for n in (2, 3, 4)] == [105.0, 110.0, 115.0]
    assert block.set_ids(3) == week_3_ids


def test_replan_takes_over_weeks_the_previous_engine_wrote(client, bench_block):
    # While a deploy builds, or for as long as a failed deploy leaves it
    # running, the previous version serves. Its engine saves the week after a
    # workout as the athlete's, with its explanation in notes.
    bench_block.train(10, 7)
    db = client.session_factory()
    week = {
        number: db.query(ExercisePrescriptionModel)
        .filter_by(week_id=bench_block.week_id(number))
        .one()
        for number in (2, 3)
    }
    week[2].source, week[2].reason = "athlete", None
    week[2].notes = "Auto-progressed: hit the top of the rep range with RPE at or near target"
    for planned in week[2].sets:
        planned.target_weight = 110.0
    # A week the athlete typed stays theirs, whatever its notes say later on.
    week[3].source, week[3].notes = "athlete", "Elbow: go lighter. Auto-progressed: no"
    db.commit()

    result = progression_service.replan_all(db)
    db.close()

    assert result.handed_over == 1
    week_2 = bench_block.plan(2)
    assert (week_2["source"], week_2["notes"]) == ("adjusted", "")
    assert week_2["reason"].startswith("Increased:")
    assert bench_block.weights(2) == [105.0, 105.0, 105.0]
    week_3 = bench_block.plan(3)
    assert (week_3["source"], week_3["notes"]) == ("athlete", "Elbow: go lighter. Auto-progressed: no")
