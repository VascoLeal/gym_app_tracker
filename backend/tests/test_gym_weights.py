"""Gym weights over HTTP (docs/progression-engine.md §4, tests I10–I11 in §12).

The ladder rules themselves are tested without a database in test_loading.py.
"""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.main import app
from app.infrastructure.database import Base, get_db
from app.infrastructure.gym_weight_models import GymWeightTierModel
from app.infrastructure.seed_data import EQUIPMENT, seed

# The author's new gym (2026-12): dumbbells every 1 kg up to 10 kg, then every 2 kg.
NEW_GYM_DUMBBELLS = [{"from_weight": 1, "step": 1}, {"from_weight": 10, "step": 2}]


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
    return _login(client, "athlete-a@example.com")


def _listed(client, headers):
    return {e["equipment_name"]: e for e in client.get("/gym-weights", headers=headers).json()}


def _stored_tiers(client):
    db = client.session_factory()
    try:
        return [(r.from_weight, r.step) for r in db.query(GymWeightTierModel).all()]
    finally:
        db.close()


def test_every_route_needs_a_login(client):
    assert client.get("/gym-weights").status_code in (401, 403)
    assert client.put("/gym-weights/Barbell", json={"tiers": []}).status_code in (401, 403)
    assert client.delete("/gym-weights/Barbell").status_code in (401, 403)


def test_lists_every_type_of_equipment_with_its_default(client, athlete):
    body = client.get("/gym-weights", headers=athlete).json()

    assert [e["equipment_name"] for e in body] == EQUIPMENT  # the seed's order
    assert all(e["is_default"] for e in body)
    listed = {e["equipment_name"]: e for e in body}
    assert listed["Barbell"]["tiers"] == [
        {"from_weight": 5.0, "step": 5.0, "sample": [5.0, 10.0, 15.0, None]}
    ]
    assert listed["Dumbbell"]["tiers"] == [
        {"from_weight": 1.0, "step": 1.0, "sample": [1.0, 2.0, 3.0, None, 9.0]},
        {"from_weight": 10.0, "step": 2.5, "sample": [10.0, 12.5, 15.0, None]},
    ]
    assert listed["Kettlebell"]["tiers"] == [
        {"from_weight": 2.5, "step": 2.5, "sample": [2.5, 5.0, 7.5, None]}
    ]


def test_saving_your_gyms_dumbbells(client, athlete):
    response = client.put(
        "/gym-weights/Dumbbell", json={"tiers": NEW_GYM_DUMBBELLS}, headers=athlete
    )

    assert response.status_code == 200
    assert response.json() == {
        "equipment_name": "Dumbbell",
        "is_default": False,
        "tiers": [
            {"from_weight": 1.0, "step": 1.0, "sample": [1.0, 2.0, 3.0, None, 9.0]},
            {"from_weight": 10.0, "step": 2.0, "sample": [10.0, 12.0, 14.0, None]},
        ],
    }
    listed = _listed(client, athlete)
    assert listed["Dumbbell"] == response.json()
    assert listed["Barbell"]["is_default"]  # the other equipment is untouched


def test_saving_replaces_every_tier(client, athlete):
    client.put("/gym-weights/Dumbbell", json={"tiers": NEW_GYM_DUMBBELLS}, headers=athlete)

    # The new first tier starts where the old one did, so the old rows must be
    # gone before the new ones go in, or the unique constraint would refuse it.
    response = client.put(
        "/gym-weights/Dumbbell", json={"tiers": [{"from_weight": 1, "step": 0.5}]}, headers=athlete
    )

    assert response.status_code == 200
    assert response.json()["tiers"] == [
        {"from_weight": 1.0, "step": 0.5, "sample": [1.0, 1.5, 2.0, None]}
    ]
    assert _stored_tiers(client) == [(Decimal("1.00"), Decimal("0.50"))]


def test_fractions_are_stored_exactly_and_names_with_spaces_work(client, athlete):
    response = client.put(
        "/gym-weights/Cable%20Machine",
        json={"tiers": [{"from_weight": 1.25, "step": 1.25}]},
        headers=athlete,
    )

    assert response.status_code == 200
    assert response.json()["tiers"][0]["sample"] == [1.25, 2.5, 3.75, None]
    assert _stored_tiers(client) == [(Decimal("1.25"), Decimal("1.25"))]


def test_i10_each_athlete_has_their_own_gym_weights(client):
    athlete_a = _login(client, "athlete-a@example.com")
    athlete_b = _login(client, "athlete-b@example.com")

    client.put(
        "/gym-weights/Barbell",
        json={"tiers": [{"from_weight": 5, "step": 2.5}]},
        headers=athlete_a,
    )
    b_barbell = _listed(client, athlete_b)["Barbell"]
    assert b_barbell["is_default"]
    assert b_barbell["tiers"][0]["step"] == 5.0

    # B going back to the default for their own barbell leaves A's alone.
    client.delete("/gym-weights/Barbell", headers=athlete_b)
    a_barbell = _listed(client, athlete_a)["Barbell"]
    assert not a_barbell["is_default"]
    assert a_barbell["tiers"][0]["step"] == 2.5


@pytest.mark.parametrize(
    ("tiers", "message"),
    [
        ([], "Add at least one tier."),
        ([{"from_weight": 5, "step": 0.1}], "Steps must be at least 0.25 kg."),
        ([{"from_weight": 0, "step": 1}], "Weights and steps must be above zero."),
        ([{"from_weight": 1.255, "step": 1}], "Use at most 2 decimal places, like 1.25."),
        (
            [{"from_weight": 10, "step": 2}, {"from_weight": 1, "step": 1}],
            "Each tier must start above the one before it.",
        ),
    ],
)
def test_i11_tiers_that_dont_make_a_ladder_are_refused_with_a_reason(
    client, athlete, tiers, message
):
    response = client.put("/gym-weights/Barbell", json={"tiers": tiers}, headers=athlete)

    assert response.status_code == 422
    assert response.json() == {"detail": message}


def test_a_refused_save_keeps_what_was_there(client, athlete):
    client.put("/gym-weights/Dumbbell", json={"tiers": NEW_GYM_DUMBBELLS}, headers=athlete)

    refused = client.put(
        "/gym-weights/Dumbbell", json={"tiers": [{"from_weight": 1, "step": 0.1}]}, headers=athlete
    )

    assert refused.status_code == 422
    assert _listed(client, athlete)["Dumbbell"]["tiers"][1]["step"] == 2.0


def test_i11_going_back_to_the_default(client, athlete):
    client.put("/gym-weights/Dumbbell", json={"tiers": NEW_GYM_DUMBBELLS}, headers=athlete)

    response = client.delete("/gym-weights/Dumbbell", headers=athlete)

    assert response.status_code == 200
    assert response.json()["is_default"] is True
    assert response.json()["tiers"][1] == {
        "from_weight": 10.0, "step": 2.5, "sample": [10.0, 12.5, 15.0, None]
    }
    assert _stored_tiers(client) == []
    # Going back when it's already the default is fine too.
    assert client.delete("/gym-weights/Dumbbell", headers=athlete).status_code == 200


def test_unknown_equipment_is_a_404(client, athlete):
    tiers = {"tiers": [{"from_weight": 5, "step": 5}]}
    assert client.put("/gym-weights/Smith%20Machine", json=tiers, headers=athlete).status_code == 404
    assert client.delete("/gym-weights/Smith%20Machine", headers=athlete).status_code == 404
