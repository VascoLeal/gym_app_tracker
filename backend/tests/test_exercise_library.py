import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.main import app
from app.infrastructure.database import Base, get_db
from app.infrastructure.exercise_models import MuscleModel
from app.infrastructure.seed_data import COARSE_MUSCLES, EXERCISES, GRANULAR_MUSCLES, seed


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


def test_list_exercises_returns_seeded_data(client):
    response = client.get("/exercises")
    assert response.status_code == 200
    names = {e["name"] for e in response.json()}
    assert "Barbell Bench Press" in names
    assert "Band External Rotation" in names
    assert len(response.json()) == len(EXERCISES)


def test_incline_bench_shows_contribution_weighting(client):
    all_exercises = client.get("/exercises").json()
    incline = next(
        e for e in all_exercises if e["name"] == "Incline Barbell Bench Press"
    )
    response = client.get(f"/exercises/{incline['id']}")
    body = response.json()

    assert "is_warmup_suitable" not in body  # deliberately removed
    assert "rep_range_min" not in body

    contributions = {m["muscle_name"]: m["contribution"] for m in body["muscles"]}
    assert contributions == {"Chest": 1.0, "Shoulders": 0.5, "Triceps": 0.3}


def test_warmup_exercise_type_links_to_a_coarse_muscle(client):
    all_exercises = client.get("/exercises").json()
    rotation = next(e for e in all_exercises if e["name"] == "Band External Rotation")

    assert rotation["exercise_type"] == "warmup"
    assert [m["muscle_name"] for m in rotation["muscles"]] == ["Shoulders"]


def test_exercises_no_longer_carry_set_types_tempos_or_rep_ranges(client):
    # D11: all three belong to the set prescription, never the exercise.
    bench = next(e for e in client.get("/exercises").json() if e["name"] == "Barbell Bench Press")
    for field in ("supported_set_types", "supported_tempos", "rep_range_min", "rep_range_max"):
        assert field not in bench


def test_seed_builds_coarse_muscles_with_finer_ones_as_children_and_is_repeatable(client):
    db = client.session_factory()
    try:
        seed(db)  # a second run must change nothing
        muscles = {m.name: m for m in db.query(MuscleModel).all()}
        assert len(muscles) == len(COARSE_MUSCLES) + len(GRANULAR_MUSCLES)

        for name, _ in COARSE_MUSCLES:
            assert muscles[name].parent_muscle_id is None
        for name, group in GRANULAR_MUSCLES:
            parent = db.get(MuscleModel, muscles[name].parent_muscle_id)
            assert parent.parent_muscle_id is None
            assert parent.muscle_group == group
    finally:
        db.close()


def test_get_nonexistent_exercise_returns_404(client):
    response = client.get("/exercises/99999")
    assert response.status_code == 404


@pytest.fixture()
def authed_client(client):
    client.post(
        "/auth/register",
        json={"email": "librarian@example.com", "password": "correct-horse-battery"},
    )
    login = client.post(
        "/auth/login",
        json={"email": "librarian@example.com", "password": "correct-horse-battery"},
    ).json()
    client.headers["Authorization"] = f"Bearer {login['access_token']}"
    return client


def _new_exercise_body(**overrides):
    body = {
        "name": "Cable Face Pull",
        "description": "",
        "equipment_name": "Cable Machine",
        "movement_category": "horizontal_pull",
        "exercise_type": "isolation",
        "notes": "",
        "muscles": [
            {"muscle_name": "Shoulders", "contribution": 1.0},
            {"muscle_name": "Back", "contribution": 0.3},
        ],
    }
    body.update(overrides)
    return body


def test_create_exercise_requires_auth(client):
    response = client.post("/exercises", json=_new_exercise_body())
    assert response.status_code == 401


def test_create_exercise_persists_muscles(authed_client):
    response = authed_client.post("/exercises", json=_new_exercise_body())
    assert response.status_code == 201
    body = response.json()

    fetched = authed_client.get(f"/exercises/{body['id']}").json()
    contributions = {m["muscle_name"]: m["contribution"] for m in fetched["muscles"]}
    assert contributions == {"Shoulders": 1.0, "Back": 0.3}


def test_create_exercise_ignores_the_old_set_type_and_tempo_fields(authed_client):
    # An app version cached from before this change may still send them.
    body = _new_exercise_body(
        supported_set_types=["straight_set"], supported_tempos=["normal"]
    )
    response = authed_client.post("/exercises", json=body)
    assert response.status_code == 201
    assert "supported_set_types" not in response.json()


def test_create_exercise_rejects_a_finer_muscle_that_is_not_offered_yet(authed_client):
    body = _new_exercise_body(muscles=[{"muscle_name": "Upper Chest", "contribution": 1.0}])
    response = authed_client.post("/exercises", json=body)
    assert response.status_code == 422
    assert "Upper Chest" in response.json()["detail"]


def test_create_exercise_rejects_the_same_muscle_twice(authed_client):
    body = _new_exercise_body(
        muscles=[
            {"muscle_name": "Chest", "contribution": 1.0},
            {"muscle_name": "Chest", "contribution": 0.5},
        ]
    )
    response = authed_client.post("/exercises", json=body)
    assert response.status_code == 422


def test_create_exercise_rejects_duplicate_name(authed_client):
    authed_client.post("/exercises", json=_new_exercise_body())
    response = authed_client.post("/exercises", json=_new_exercise_body())
    assert response.status_code == 409


def test_create_exercise_rejects_unknown_muscle(authed_client):
    body = _new_exercise_body(
        muscles=[{"muscle_name": "Not A Real Muscle", "contribution": 1.0}]
    )
    response = authed_client.post("/exercises", json=body)
    assert response.status_code == 422


def test_edit_exercise_replaces_muscles_and_renames(authed_client):
    created = authed_client.post("/exercises", json=_new_exercise_body()).json()

    response = authed_client.patch(
        f"/exercises/{created['id']}",
        json=_new_exercise_body(
            name="Cable Face Pull (renamed)",
            muscles=[{"muscle_name": "Triceps", "contribution": 0.6}],
        ),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Cable Face Pull (renamed)"
    assert [m["muscle_name"] for m in body["muscles"]] == ["Triceps"]


def test_edit_nonexistent_exercise_returns_404(authed_client):
    response = authed_client.patch("/exercises/99999", json=_new_exercise_body())
    assert response.status_code == 404


def test_edit_exercise_rejects_renaming_to_an_existing_name(authed_client):
    authed_client.post("/exercises", json=_new_exercise_body())
    other = authed_client.post(
        "/exercises", json=_new_exercise_body(name="Another Exercise")
    ).json()

    response = authed_client.patch(
        f"/exercises/{other['id']}", json=_new_exercise_body(name="Cable Face Pull")
    )
    assert response.status_code == 409
