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


def _create_mesocycle(client, athlete_id, exercise_ids, weeks, final_week_strategy):
    created = client.post(
        "/mesocycles",
        json={
            "name": "Block 1",
            "number_of_weeks": weeks,
            "final_week_strategy": final_week_strategy,
            "workout_templates": [{
                "name": "Push A", "order_in_split": 1,
                "exercise_ids": [exercise_ids["Barbell Bench Press"]],
            }],
        },
    ).json()
    return created  # a draft: _start_session starts it after week 1 is planned


def _start_session(client, mesocycle_id):
    """Starts the mesocycle the first time it's needed, then its next
    session. Tests plan week 1 on the draft first, since a mesocycle can't
    start without it; any slot left unplanned gets a default set."""
    mesocycle = client.get(f"/mesocycles/{mesocycle_id}").json()
    if mesocycle["status"] == "draft":
        assert plan_and_start(client, mesocycle).status_code == 200
    return client.post(f"/mesocycles/{mesocycle_id}/sessions/start")


def _prescribe_week_1(client, mesocycle):
    slot = mesocycle["workout_templates"][0]["exercises"][0]
    week_1 = mesocycle["weeks"][0]
    client.post(
        f"/template-exercises/{slot['id']}/prescriptions",
        json={
            "week_id": week_1["id"], "notes": "",
            "sets": [{"set_type": "straight_set", "tempo": "normal",
                      "rep_range_min": 8, "rep_range_max": 10, "target_weight": 100.0}],
        },
    )
    return slot


def _run_session(client, mesocycle_id, actual_weight, actual_reps, actual_rpe):
    """Starts the next session, logs the given performance against every
    prescribed set for the day's exercise (correctly linked by
    set_prescription_id), and completes it. Returns the completed session."""
    session = _start_session(client, mesocycle_id).json()
    performed_exercise_id = session["performed_exercises"][0]["id"]
    for prescribed_set in session["performed_exercises"][0]["prescribed_sets"]:
        client.post(
            f"/performed-exercises/{performed_exercise_id}/sets",
            json={
                "set_prescription_id": prescribed_set["id"],
                "actual_weight": actual_weight,
                "actual_reps": actual_reps,
                "actual_rpe": actual_rpe,
            },
        )
    return client.post(f"/workout-sessions/{session['id']}/complete").json()


def test_hitting_top_of_range_auto_generates_increased_weight_for_next_week(
    client, athlete_id, exercise_ids
):
    mesocycle = _create_mesocycle(client, athlete_id, exercise_ids, weeks=4, final_week_strategy="normal")
    _prescribe_week_1(client, mesocycle)

    # Hit the top of the range (10 reps) at week 1's target RPE (7.0).
    _run_session(client, mesocycle["id"], actual_weight=100.0, actual_reps=10, actual_rpe=7.0)

    week_2_id = mesocycle["weeks"][1]["id"]
    prescriptions = client.get(f"/weeks/{week_2_id}/prescriptions").json()
    assert len(prescriptions) == 1
    assert "Auto-progressed" in prescriptions[0]["notes"]
    assert "hit the top of the rep range" in prescriptions[0]["notes"]
    assert prescriptions[0]["sets"][0]["target_weight"] == 105.0  # 100 -> next barbell rung


def test_missing_reps_auto_generates_decreased_weight(client, athlete_id, exercise_ids):
    mesocycle = _create_mesocycle(client, athlete_id, exercise_ids, weeks=4, final_week_strategy="normal")
    _prescribe_week_1(client, mesocycle)

    # Missed the bottom of the range (8).
    _run_session(client, mesocycle["id"], actual_weight=100.0, actual_reps=6, actual_rpe=9.5)

    week_2_id = mesocycle["weeks"][1]["id"]
    prescriptions = client.get(f"/weeks/{week_2_id}/prescriptions").json()
    assert "missed the bottom of the rep range" in prescriptions[0]["notes"]
    assert prescriptions[0]["sets"][0]["target_weight"] == 95.0  # 100 -> prior barbell rung


def test_reduced_load_deload_week_gets_flat_fifty_percent_regardless_of_performance(
    client, athlete_id, exercise_ids
):
    # 4 weeks, reduced_load -> week 4 is the deload week.
    mesocycle = _create_mesocycle(client, athlete_id, exercise_ids, weeks=4, final_week_strategy="reduced_load")
    _prescribe_week_1(client, mesocycle)

    # Week 1 (target_weight=100, manually set): crush it -> week 2 auto-set to 105.0 (100*1.05).
    _run_session(client, mesocycle["id"], actual_weight=100.0, actual_reps=10, actual_rpe=7.0)
    # Week 2 (target_weight=105.0): crush it -> week 3 auto-set to 110.0 (105*1.05=110.25, rounds to 110).
    _run_session(client, mesocycle["id"], actual_weight=105.0, actual_reps=10, actual_rpe=7.0)
    # Week 3 (target_weight=110.0, the last NORMAL week): crush it -> week 4 is the deload
    # week, so this should get a flat 50% cut (55.0), NOT another "increase".
    _run_session(client, mesocycle["id"], actual_weight=110.0, actual_reps=10, actual_rpe=7.0)

    week_4_id = mesocycle["weeks"][3]["id"]
    prescriptions = client.get(f"/weeks/{week_4_id}/prescriptions").json()
    assert len(prescriptions) == 1
    assert "deload week" in prescriptions[0]["notes"]
    assert prescriptions[0]["sets"][0]["target_weight"] == 55.0  # 110 * 0.5


def test_rest_deload_week_gets_no_generated_prescription(client, athlete_id, exercise_ids):
    mesocycle = _create_mesocycle(client, athlete_id, exercise_ids, weeks=4, final_week_strategy="rest")
    _prescribe_week_1(client, mesocycle)

    completed = None
    for _ in range(3):  # 3 normal weeks required for a 4-week "rest" mesocycle
        completed = _run_session(client, mesocycle["id"], actual_weight=100.0, actual_reps=10, actual_rpe=7.0)

    assert completed["status"] == "completed"  # mesocycle finished, week 4 never needed
    week_4_id = mesocycle["weeks"][3]["id"]
    assert client.get(f"/weeks/{week_4_id}/prescriptions").json() == []


def test_exercise_swap_does_not_generate_a_recommendation(client, athlete_id, exercise_ids):
    mesocycle = _create_mesocycle(client, athlete_id, exercise_ids, weeks=4, final_week_strategy="normal")
    _prescribe_week_1(client, mesocycle)

    session = _start_session(client, mesocycle['id']).json()
    performed_exercise_id = session["performed_exercises"][0]["id"]
    prescribed_set_id = session["performed_exercises"][0]["prescribed_sets"][0]["id"]

    from app.infrastructure.session_models import PerformedExerciseModel

    db = client.session_factory()
    row = db.query(PerformedExerciseModel).filter(
        PerformedExerciseModel.id == performed_exercise_id
    ).first()
    row.exercise_id = exercise_ids["Incline Barbell Bench Press"]  # swap
    db.commit()
    db.close()

    client.post(
        f"/performed-exercises/{performed_exercise_id}/sets",
        json={"set_prescription_id": prescribed_set_id,
              "actual_weight": 100.0, "actual_reps": 10, "actual_rpe": 7.0},
    )
    client.post(f"/workout-sessions/{session['id']}/complete")

    week_2_id = mesocycle["weeks"][1]["id"]
    assert client.get(f"/weeks/{week_2_id}/prescriptions").json() == []


def test_dumbbell_tiered_increment_below_ten(client, athlete_id, exercise_ids):
    mesocycle = client.post(
        "/mesocycles",
        json={
            "name": "Arms Block", "number_of_weeks": 4,
            "final_week_strategy": "normal",
            "workout_templates": [{
                "name": "Arms A", "order_in_split": 1,
                "exercise_ids": [exercise_ids["Dumbbell Bicep Curl"]],
            }],
        },
    ).json()
    slot = mesocycle["workout_templates"][0]["exercises"][0]
    week_1 = mesocycle["weeks"][0]
    client.post(
        f"/template-exercises/{slot['id']}/prescriptions",
        json={
            "week_id": week_1["id"], "notes": "",
            "sets": [{"set_type": "straight_set", "tempo": "normal",
                      "rep_range_min": 10, "rep_range_max": 12, "target_weight": 8.0}],
        },
    )

    _run_session(client, mesocycle["id"], actual_weight=8.0, actual_reps=12, actual_rpe=7.0)

    week_2_id = mesocycle["weeks"][1]["id"]
    prescriptions = client.get(f"/weeks/{week_2_id}/prescriptions").json()
    assert prescriptions[0]["sets"][0]["target_weight"] == 9.0  # +1kg below the 10kg tier


def test_warmup_sets_excluded_from_decision_and_carried_forward_unchanged(
    client, athlete_id, exercise_ids
):
    """Directly validates the bug the author's bench-press example
    surfaced: a prescription mixing warm-up sets (different weight/reps,
    no real rep-range target) with working sets must base the progression
    decision ONLY on the working sets, and must leave warm-up weights
    untouched in the generated next week."""
    mesocycle = _create_mesocycle(client, athlete_id, exercise_ids, weeks=4, final_week_strategy="normal")
    slot = mesocycle["workout_templates"][0]["exercises"][0]
    week_1 = mesocycle["weeks"][0]

    prescription = client.post(
        f"/template-exercises/{slot['id']}/prescriptions",
        json={
            "week_id": week_1["id"], "notes": "",
            "sets": [
                {"set_type": "warmup_set", "tempo": "normal",
                 "rep_range_min": 10, "rep_range_max": 10, "target_weight": 20.0},
                {"set_type": "warmup_set", "tempo": "normal",
                 "rep_range_min": 6, "rep_range_max": 6, "target_weight": 40.0},
                {"set_type": "warmup_set", "tempo": "normal",
                 "rep_range_min": 4, "rep_range_max": 4, "target_weight": 50.0},
                {"set_type": "straight_set", "tempo": "normal",
                 "rep_range_min": 8, "rep_range_max": 10, "target_weight": 55.0},
                {"set_type": "straight_set", "tempo": "normal",
                 "rep_range_min": 8, "rep_range_max": 10, "target_weight": 55.0},
                {"set_type": "straight_set", "tempo": "normal",
                 "rep_range_min": 8, "rep_range_max": 10, "target_weight": 55.0},
            ],
        },
    ).json()

    session = _start_session(client, mesocycle['id']).json()
    performed_exercise_id = session["performed_exercises"][0]["id"]
    prescribed_sets = session["performed_exercises"][0]["prescribed_sets"]

    # Log warm-ups exactly as prescribed (their own light weights/low reps —
    # if these were ever compared against the WORKING rep range of 8-10,
    # a 4-rep warm-up set would look like a badly missed set).
    warmup_actuals = [(20.0, 10, None), (40.0, 6, None), (50.0, 4, None)]
    working_actuals = [(55.0, 10, 7.0), (55.0, 10, 7.0), (55.0, 10, 7.0)]
    for prescribed_set, (weight, reps, rpe) in zip(
        prescribed_sets, warmup_actuals + working_actuals
    ):
        client.post(
            f"/performed-exercises/{performed_exercise_id}/sets",
            json={"set_prescription_id": prescribed_set["id"],
                  "actual_weight": weight, "actual_reps": reps, "actual_rpe": rpe},
        )
    client.post(f"/workout-sessions/{session['id']}/complete")

    week_2_id = mesocycle["weeks"][1]["id"]
    next_prescription = client.get(f"/weeks/{week_2_id}/prescriptions").json()[0]

    # Working sets hit the top of their range (10) at target RPE -> increase.
    assert "hit the top of the rep range" in next_prescription["notes"]
    next_sets = next_prescription["sets"]
    warmup_weights = [s["target_weight"] for s in next_sets if s["set_type"] == "warmup_set"]
    working_weights = [s["target_weight"] for s in next_sets if s["set_type"] == "straight_set"]

    assert warmup_weights == [20.0, 40.0, 50.0]  # unchanged
    assert working_weights == [60.0, 60.0, 60.0]  # 55 -> next barbell rung
