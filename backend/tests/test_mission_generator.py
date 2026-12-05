from decimal import Decimal

import pytest
from sqlalchemy import select

from app.database import get_session
from app.mission_generator import generate_offers
from app.models import Aircraft, Airport, Mission
from test_assignments import account


def test_generated_offers_enforce_profiles_and_are_repeatable(client):
    _, alice = account(client, "alice")
    client.post("/pilots", headers=alice, json={"name": "Alice"})
    generator = client.app.dependency_overrides[get_session]()
    try:
        session = next(generator)
        session.add_all(
            [
                Airport(
                    identifier="LSZB",
                    name="Bern",
                    latitude=46,
                    longitude=7,
                    longest_runway_ft=4000,
                ),
                Airport(
                    identifier="LSZA",
                    name="Lugano",
                    latitude=46,
                    longitude=8,
                    longest_runway_ft=4000,
                ),
                Airport(
                    identifier="LSZL",
                    name="Short",
                    latitude=46,
                    longitude=7.5,
                    longest_runway_ft=1000,
                ),
                Airport(
                    identifier="LSZH",
                    name="Far",
                    latitude=49,
                    longitude=7,
                    longest_runway_ft=4000,
                ),
            ]
        )
        session.commit()
        plane = client.post(
            "/aircraft",
            headers=alice,
            json={
                "registration": "HB-GEN",
                "aircraft_type": "C172",
                "airport_identifier": "LSZB",
            },
        ).json()
        profile = {
            "passenger_capacity": 3,
            "cargo_capacity_kg": "150.00",
            "minimum_runway_ft": 2000,
            "range_nm": 100,
        }
        assert (
            client.put(
                f"/aircraft/{plane['id']}/performance", headers=alice, json=profile
            ).status_code
            == 200
        )
        aircraft = session.get(Aircraft, plane["id"])
        session.refresh(aircraft)
        args = (session, aircraft, "cargo", None, "100", "CHF", 1000, 100, 10)
        assert generate_offers(*args) == (1, 0)
        assert generate_offers(*args) == (0, 1)
        assert generate_offers(
            session, aircraft, "cargo", None, "100.00", "CHF", 1000, 100, 10
        ) == (0, 1)
        mission = session.scalar(select(Mission).where(Mission.generated.is_(True)))
        assert mission.arrival_airport == "LSZA"
        assert mission.cargo_kg == Decimal("100.00")
        # 1 degree longitude at 46 degrees latitude is about 41.7 NM.
        assert mission.reward_minor_units == 5171
        mission_id = str(mission.id)

        assert (
            client.put(
                f"/aircraft/{plane['id']}/performance",
                headers=alice,
                json=profile | {"cargo_capacity_kg": "99"},
            ).status_code
            == 200
        )
        response = client.post(
            f"/missions/{mission_id}/accept",
            headers=alice,
            json={"aircraft_id": plane["id"]},
        )
        assert response.status_code == 409
        assert "requirements" in response.json()["detail"]
        assert (
            client.put(
                f"/aircraft/{plane['id']}/performance", headers=alice, json=profile
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/missions/{mission_id}/accept",
                headers=alice,
                json={"aircraft_id": plane["id"]},
            ).status_code
            == 201
        )
        assert (
            client.put(
                f"/aircraft/{plane['id']}/performance", headers=alice, json=profile
            ).status_code
            == 409
        )
    finally:
        generator.close()


def test_generation_rejects_bad_inputs(client):
    _, alice = account(client, "alice")
    generator = client.app.dependency_overrides[get_session]()
    try:
        session = next(generator)
        session.add(
            Airport(
                identifier="LSZB",
                name="Bern",
                latitude=46,
                longitude=7,
                longest_runway_ft=4000,
            )
        )
        session.commit()
        plane = client.post(
            "/aircraft",
            headers=alice,
            json={
                "registration": "HB-GEN",
                "aircraft_type": "C172",
                "airport_identifier": "LSZB",
            },
        ).json()
        aircraft = session.get(Aircraft, plane["id"])
        with pytest.raises(ValueError, match="performance profile"):
            generate_offers(
                session, aircraft, "cargo", None, "100", "CHF", 1000, 100, 10
            )
        with pytest.raises(ValueError, match="Reward"):
            generate_offers(session, aircraft, "cargo", None, "100", "CHF", 0, 0, 10)
    finally:
        generator.close()


def test_passenger_generation_and_profile_permissions(client):
    _, alice = account(client, "alice")
    _, bob = account(client, "bob")
    generator = client.app.dependency_overrides[get_session]()
    try:
        session = next(generator)
        session.add_all(
            [
                Airport(
                    identifier="LSZB",
                    name="Bern",
                    latitude=46,
                    longitude=7,
                    longest_runway_ft=4000,
                ),
                Airport(
                    identifier="LSZA",
                    name="Lugano",
                    latitude=46,
                    longitude=8,
                    longest_runway_ft=4000,
                ),
            ]
        )
        session.commit()
        plane = client.post(
            "/aircraft",
            headers=alice,
            json={
                "registration": "HB-PAX",
                "aircraft_type": "C172",
                "airport_identifier": "LSZB",
            },
        ).json()
        profile = {
            "passenger_capacity": 2,
            "cargo_capacity_kg": "0",
            "minimum_runway_ft": 2000,
            "range_nm": 100,
        }
        url = f"/aircraft/{plane['id']}/performance"
        assert client.put(url, headers=bob, json=profile).status_code == 404
        assert (
            client.put(url, headers=alice, json=profile | {"range_nm": 0}).status_code
            == 422
        )
        assert client.put(url, headers=alice, json=profile).status_code == 200
        aircraft = session.get(Aircraft, plane["id"])
        session.refresh(aircraft)
        assert generate_offers(
            session, aircraft, "passenger", 3, None, "CHF", 100, 1, 10
        ) == (0, 0)
        assert generate_offers(
            session, aircraft, "passenger", 2, None, "CHF", 100, 1, 10
        ) == (1, 0)
    finally:
        generator.close()
