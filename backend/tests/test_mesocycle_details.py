"""N2 (2026-12-08): a mesocycle's details and the refusals the app shows.

Lengths run from 1 to 52 weeks, and a 1-week mesocycle can only end with a
normal week (B5). A draft's length and final week can change, and shortening
it removes the later weeks with their plans (B1). Refusals name things in the
athlete's words, with no ids or internal status names (B2).
"""

import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.main import app
from app.application.mesocycle_service import compute_week_target_rpes
from app.infrastructure.database import Base, get_db
from app.infrastructure.mesocycle_models import ExercisePrescriptionModel, SetPrescriptionModel
from app.infrastructure.seed_data import seed
from tests.planning import plan_and_start


@pytest.fixture()
def client():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    # Shortening a draft relies on the database's ON DELETE CASCADE to remove
    # the plans of the weeks it deletes, as Postgres does; SQLite only
    # enforces foreign keys when told to.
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
    test_client = TestClient(app)
    test_client.session_factory = TestingSessionLocal
    yield test_client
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


def _create(client, exercise_ids, name="Block A", weeks=4, final_week="normal"):
    return client.post(
        "/mesocycles",
        json={
            "name": name, "number_of_weeks": weeks, "final_week_strategy": final_week,
            "workout_templates": [
                {"name": "Push A", "order_in_split": 1,
                 "exercise_ids": [exercise_ids["Barbell Bench Press"]]},
            ],
        },
    )


def _week_id(mesocycle, number):
    return next(w["id"] for w in mesocycle["weeks"] if w["week_number"] == number)


def _slot_id(mesocycle):
    return mesocycle["workout_templates"][0]["exercises"][0]["id"]


def _plan(client, mesocycle, number):
    """The bench press's plan for week `number`, or None."""
    plans = client.get(f"/weeks/{_week_id(mesocycle, number)}/prescriptions").json()
    return next((p for p in plans if p["template_exercise_id"] == _slot_id(mesocycle)), None)


def _weights(plan):
    return [s["target_weight"] for s in sorted(plan["sets"], key=lambda s: s["set_number"])]


def _plan_week_1(client, mesocycle, weight=100.0):
    response = client.post(
        f"/template-exercises/{_slot_id(mesocycle)}/prescriptions",
        json={"week_id": _week_id(mesocycle, 1), "sets": [
            {"set_type": "straight_set", "tempo": "normal",
             "rep_range_min": 8, "rep_range_max": 10, "target_weight": weight},
        ] * 3},
    )
    assert response.status_code == 201, response.text


def _in_the_athletes_words(detail):
    """No ids, quoted status names or snake_case: the app shows a refusal
    as it is."""
    assert "id=" not in detail
    assert not re.search(r"'(draft|active|completed|abandoned|in_progress)'", detail)
    assert not re.search(r"\b[a-z]+_[a-z_]+\b", detail)


# --- Length (B5) ---


@pytest.mark.parametrize("weeks", [1, 2, 3, 13, 52])
def test_lengths_from_1_to_52_weeks_are_accepted(client, athlete_id, exercise_ids, weeks):
    response = _create(client, exercise_ids, weeks=weeks)
    assert response.status_code == 201, response.text
    assert [w["week_number"] for w in response.json()["weeks"]] == list(range(1, weeks + 1))


def test_lengths_outside_1_to_52_are_refused_in_words(client, athlete_id, exercise_ids):
    for weeks in (0, 53):
        response = _create(client, exercise_ids, weeks=weeks)
        assert response.status_code == 422
        assert response.json()["detail"] == "A mesocycle can be 1 to 52 weeks long."

    draft = _create(client, exercise_ids, weeks=4).json()
    response = client.patch(f"/mesocycles/{draft['id']}", json={"number_of_weeks": 53})
    assert response.status_code == 422
    assert response.json()["detail"] == "A mesocycle can be 1 to 52 weeks long."
    assert len(client.get(f"/mesocycles/{draft['id']}").json()["weeks"]) == 4


@pytest.mark.parametrize("final_week", ["reduced_load", "rest", "strength_test"])
def test_a_1_week_mesocycle_can_only_end_normally(client, athlete_id, exercise_ids, final_week):
    response = _create(client, exercise_ids, weeks=1, final_week=final_week)
    assert response.status_code == 422
    assert response.json()["detail"] == (
        "A 1-week mesocycle has no separate final week, so its final week can only be Normal."
    )


def test_a_1_week_mesocycle_is_one_normal_week_at_rpe_7(client, athlete_id, exercise_ids):
    mesocycle = _create(client, exercise_ids, weeks=1, final_week="normal").json()
    assert mesocycle["weeks"] == [
        {"id": mesocycle["weeks"][0]["id"], "week_number": 1, "is_deload": False, "target_rpe": 7.0}
    ]

    # It trains like any other: plan week 1, start, one workout per day, done.
    assert plan_and_start(client, mesocycle).status_code == 200
    session = client.post(f"/mesocycles/{mesocycle['id']}/sessions/start").json()
    completed = client.post(f"/workout-sessions/{session['id']}/complete")
    assert completed.status_code == 200
    assert client.get(f"/mesocycles/{mesocycle['id']}").json()["status"] == "completed"


def test_a_single_training_week_stays_at_the_start_of_the_ramp():
    # Nothing to ramp over, so it's RPE 7, as week 1 is in every block.
    assert compute_week_target_rpes(1, "normal") == {1: 7.0}
    assert compute_week_target_rpes(2, "reduced_load") == {1: 7.0, 2: None}
    assert compute_week_target_rpes(2, "rest") == {1: 7.0, 2: None}
    # Two training weeks ramp from 7 to 10, as any longer block does.
    assert compute_week_target_rpes(2, "normal") == {1: 7.0, 2: 10.0}
    assert compute_week_target_rpes(2, "strength_test") == {1: 7.0, 2: 10.0}


def test_a_52_week_ramp_still_runs_from_7_to_10():
    targets = compute_week_target_rpes(52, "reduced_load")
    assert targets[1] == 7.0
    assert targets[51] == 10.0
    assert targets[52] is None
    ramp = [targets[n] for n in range(1, 52)]
    assert ramp == sorted(ramp)


def test_shortening_to_1_week_needs_a_normal_final_week(client, athlete_id, exercise_ids):
    draft = _create(client, exercise_ids, weeks=4, final_week="rest").json()

    # Checked on the result: the draft would still end in Rest.
    response = client.patch(f"/mesocycles/{draft['id']}", json={"number_of_weeks": 1})
    assert response.status_code == 422
    unchanged = client.get(f"/mesocycles/{draft['id']}").json()
    assert (len(unchanged["weeks"]), unchanged["final_week_strategy"]) == (4, "rest")

    response = client.patch(
        f"/mesocycles/{draft['id']}",
        json={"number_of_weeks": 1, "final_week_strategy": "normal"},
    )
    assert response.status_code == 200
    body = response.json()
    assert (len(body["weeks"]), body["final_week_strategy"]) == (1, "normal")


# --- A draft's details (B1) ---


def test_shortening_a_draft_removes_the_later_weeks_and_their_plans(
    client, athlete_id, exercise_ids
):
    draft = _create(client, exercise_ids, weeks=8, final_week="reduced_load").json()
    _plan_week_1(client, draft, weight=100.0)
    # Week 6 becomes the athlete's own, as the app's Change does.
    week_6 = _plan(client, draft, 6)
    saved = client.put(
        f"/exercise-prescriptions/{week_6['id']}/sets",
        json={"sets": [{**s, "target_weight": 120.0} for s in week_6["sets"]]},
    )
    assert saved.status_code == 200
    assert _weights(_plan(client, draft, 4)) == [115.0] * 3  # a normal week, before
    removed_weeks = [_week_id(draft, n) for n in (5, 6, 7, 8)]

    response = client.patch(f"/mesocycles/{draft['id']}", json={"number_of_weeks": 4})

    assert response.status_code == 200
    shortened = response.json()
    assert [(w["week_number"], w["is_deload"], w["target_rpe"]) for w in shortened["weeks"]] == [
        (1, False, 7.0), (2, False, 9.0), (3, False, 10.0), (4, True, None),
    ]
    # Weeks 5-8 are gone, with every plan in them, the athlete's week 6 too.
    with client.session_factory() as db:
        left = db.query(ExercisePrescriptionModel).filter(
            ExercisePrescriptionModel.week_id.in_(removed_weeks)
        ).count()
        orphans = db.query(SetPrescriptionModel).filter(
            ~SetPrescriptionModel.exercise_prescription_id.in_(
                db.query(ExercisePrescriptionModel.id)
            )
        ).count()
    assert (left, orphans) == (0, 0)
    # Week 4 is the final week now, so the engine rebuilt it as one.
    week_4 = _plan(client, shortened, 4)
    assert week_4["source"] == "projected"
    assert _weights(week_4) == [55.0] * 3
    assert week_4["reason"].startswith("Reduced load")
    assert _weights(_plan(client, shortened, 1)) == [100.0] * 3


def test_a_draft_can_be_renamed_and_reshaped_in_one_save(client, athlete_id, exercise_ids):
    draft = _create(client, exercise_ids, weeks=4).json()
    response = client.patch(
        f"/mesocycles/{draft['id']}",
        json={"name": "Block B", "number_of_weeks": 6, "final_week_strategy": "rest"},
    )
    assert response.status_code == 200
    body = response.json()
    assert (body["name"], len(body["weeks"]), body["final_week_strategy"]) == ("Block B", 6, "rest")


def test_the_running_mesocycle_can_be_renamed_but_not_reshaped(client, athlete_id, exercise_ids):
    mesocycle = _create(client, exercise_ids).json()
    plan_and_start(client, mesocycle)

    response = client.patch(f"/mesocycles/{mesocycle['id']}", json={"name": "Push block"})
    assert response.status_code == 200
    assert response.json()["name"] == "Push block"

    response = client.patch(f"/mesocycles/{mesocycle['id']}", json={"number_of_weeks": 6})
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Can't change length or final week after the mesocycle has started."
    )


def test_a_finished_mesocycle_cannot_be_renamed(client, athlete_id, exercise_ids):
    mesocycle = _create(client, exercise_ids).json()
    plan_and_start(client, mesocycle)
    client.post(f"/mesocycles/{mesocycle['id']}/stop", json={"keep_as_history": True})

    response = client.patch(f"/mesocycles/{mesocycle['id']}", json={"name": "Renamed"})
    assert response.status_code == 409
    assert response.json()["detail"] == "This mesocycle has ended, so it can't be changed."


# --- Refusals that name things (B2) ---


def test_starting_a_draft_while_another_runs_names_the_running_one(
    client, athlete_id, exercise_ids
):
    running = _create(client, exercise_ids, name="Push/Pull block").json()
    plan_and_start(client, running)
    draft = _create(client, exercise_ids, name="Next block").json()

    response = plan_and_start(client, draft)

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail == (
        "Only one mesocycle can run at a time, and “Push/Pull block” is running. "
        "Stop it first (Home → View mesocycle → Stop mesocycle), then start this one."
    )
    _in_the_athletes_words(detail)


def test_starting_a_workout_while_one_is_open_names_its_day(client, athlete_id, exercise_ids):
    mesocycle = _create(client, exercise_ids).json()
    plan_and_start(client, mesocycle)
    client.post(f"/mesocycles/{mesocycle['id']}/sessions/start")

    response = client.post(f"/mesocycles/{mesocycle['id']}/sessions/start")

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail == "The Push A workout is already in progress. Continue it instead."
    _in_the_athletes_words(detail)


def test_refusals_from_an_out_of_date_screen_use_the_apps_words(
    client, athlete_id, exercise_ids
):
    running = _create(client, exercise_ids, name="Running").json()
    plan_and_start(client, running)
    draft = _create(client, exercise_ids, name="Draft").json()
    session = client.post(f"/mesocycles/{running['id']}/sessions/start").json()
    client.post(f"/workout-sessions/{session['id']}/complete")

    expected = [
        (client.post(f"/mesocycles/{running['id']}/start"),
         "Only a draft can be started, and this mesocycle is already running."),
        (client.patch(f"/mesocycles/{running['id']}/order", json={"new_position": 1}),
         "Only drafts can be reordered, and this mesocycle is already running."),
        (client.post(f"/mesocycles/{draft['id']}/stop", json={"keep_as_history": True}),
         "Only a running mesocycle can be stopped, and this mesocycle is still a draft."),
        (client.post(f"/workout-sessions/{session['id']}/complete"),
         "This workout is already completed."),
        (client.post(f"/workout-sessions/{session['id']}/abandon"),
         "This workout is already completed."),
    ]

    # Stopping closes the open workout; a screen still showing it can't
    # complete it or start another.
    open_session = client.post(f"/mesocycles/{running['id']}/sessions/start").json()
    client.post(f"/mesocycles/{running['id']}/stop", json={"keep_as_history": True})
    expected += [
        (client.post(f"/workout-sessions/{open_session['id']}/complete"),
         "This workout has been closed."),
        (client.post(f"/mesocycles/{running['id']}/sessions/start"),
         "Workouts can only be started in a running mesocycle."),
        (client.post(f"/mesocycles/{running['id']}/start"),
         "Only a draft can be started, and this mesocycle has been stopped."),
        (client.post(f"/mesocycles/{running['id']}/stop", json={"keep_as_history": True}),
         "Only a running mesocycle can be stopped, and this mesocycle has been stopped."),
        (client.patch(f"/mesocycles/{running['id']}", json={"name": "Renamed"}),
         "This mesocycle has ended, so it can't be changed."),
    ]

    for response, detail in expected:
        assert response.status_code == 409, response.text
        assert response.json()["detail"] == detail
        _in_the_athletes_words(detail)


def test_not_found_refusals_name_what_the_app_calls_it(client, athlete_id, exercise_ids):
    expected = [
        (client.delete("/workout-templates/999999"), "Training day not found."),
        (client.delete("/template-exercises/999999"), "Exercise not found in this mesocycle."),
        (client.post("/exercise-prescriptions/999999/reset"),
         "That week's plan no longer exists. Go back and open it again."),
        (client.get("/workout-sessions/999999"), "Workout not found."),
        (client.post("/performed-exercises/999999/sets", json={"actual_reps": 8}),
         "Exercise not found in this workout."),
    ]
    for response, detail in expected:
        assert response.status_code == 404, response.text
        assert response.json()["detail"] == detail
        _in_the_athletes_words(detail)


def test_a_set_no_longer_in_the_plan_is_refused_in_words(client, athlete_id, exercise_ids):
    mesocycle = _create(client, exercise_ids).json()
    plan_and_start(client, mesocycle)
    session = client.post(f"/mesocycles/{mesocycle['id']}/sessions/start").json()
    exercise = session["performed_exercises"][0]
    other = _create(client, exercise_ids, name="Other").json()
    _plan_week_1(client, other)
    foreign_set_id = _plan(client, other, 1)["sets"][0]["id"]

    response = client.post(
        f"/performed-exercises/{exercise['id']}/sets",
        json={"set_prescription_id": foreign_set_id, "actual_reps": 8, "actual_rpe": 8},
    )

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail == "This set isn't in this week's plan any more. Go back and open the workout again."
    _in_the_athletes_words(detail)
