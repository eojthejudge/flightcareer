import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import Session

from app import assignments
from app.database import get_session
from app.models import Aircraft, Airport, Mission, MissionAssignment, Pilot, User


def account(client, name):
    password = "a-long-test-password"
    user = client.post(
        "/auth/register", json={"username": name, "password": password}
    ).json()
    token = client.post(
        "/auth/login", json={"username": name, "password": password}
    ).json()["access_token"]
    return user["id"], {"Authorization": f"Bearer {token}"}


def seed_offers(client):
    generator = client.app.dependency_overrides[get_session]()
    try:
        session = next(generator)
        session.add_all(
            [
                Airport(identifier="LSZB", name="Bern", latitude=46, longitude=7),
                Airport(identifier="LSZA", name="Lugano", latitude=46, longitude=8),
            ]
        )
        missions = [
            Mission(
                reference=f"TEST-{index}",
                title="Test",
                kind="passenger",
                departure_airport="LSZB",
                arrival_airport="LSZA",
                reward_minor_units=100,
                currency="CHF",
                passenger_count=1,
            )
            for index in range(3)
        ]
        session.add_all(missions)
        session.commit()
        return [str(mission.id) for mission in missions]
    finally:
        generator.close()


def test_acceptance_permissions_and_reservation(client):
    alice_id, alice = account(client, "alice")
    _, bob = account(client, "bob")
    _, charlie = account(client, "charlie")
    missions = seed_offers(client)
    company = client.post("/companies", headers=alice, json={"name": "Alpine"}).json()
    assert (
        client.post(
            f"/companies/{company['id']}/members",
            headers=alice,
            json={"username": "bob"},
        ).status_code
        == 201
    )
    details = {
        "registration": "HB-ALP",
        "aircraft_type": "C172",
        "airport_identifier": "LSZB",
        "company_id": company["id"],
    }
    shared = client.post("/aircraft", headers=alice, json=details).json()
    personal = client.post(
        "/aircraft",
        headers=alice,
        json=details | {"registration": "HB-OWN", "company_id": None},
    ).json()
    wrong_location = client.post(
        "/aircraft",
        headers=alice,
        json=details | {"registration": "HB-OTHER", "airport_identifier": "LSZA"},
    ).json()
    url = f"/missions/{missions[0]}/accept"
    assert client.post(url, json={"aircraft_id": shared["id"]}).status_code == 401
    assert (
        client.post(url, headers=bob, json={"aircraft_id": shared["id"]}).status_code
        == 409
    )
    bob_pilot = client.post("/pilots", headers=bob, json={"name": "Bob"}).json()
    client.post("/pilots", headers=charlie, json={"name": "Charlie"})
    assert (
        client.post(
            url, headers=charlie, json={"aircraft_id": shared["id"]}
        ).status_code
        == 404
    )
    assert (
        client.post(url, headers=bob, json={"aircraft_id": personal["id"]}).status_code
        == 404
    )
    assert (
        client.post(
            url, headers=bob, json={"aircraft_id": wrong_location["id"]}
        ).status_code
        == 409
    )
    assert (
        client.post(
            url, headers=bob, json={"aircraft_id": shared["id"], "pilot_id": alice_id}
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/missions/{uuid.uuid4()}/accept",
            headers=bob,
            json={"aircraft_id": shared["id"]},
        ).status_code
        == 404
    )

    accepted = client.post(url, headers=bob, json={"aircraft_id": shared["id"]})
    assert accepted.status_code == 201
    assert accepted.json() == {
        "id": accepted.json()["id"],
        "mission_id": missions[0],
        "pilot_id": bob_pilot["id"],
        "aircraft_id": shared["id"],
    }
    assert (
        client.post(url, headers=bob, json={"aircraft_id": shared["id"]}).status_code
        == 409
    )
    assert (
        client.post(
            f"/missions/{missions[1]}/accept",
            headers=bob,
            json={"aircraft_id": shared["id"]},
        ).status_code
        == 409
    )
    assert {
        mission["id"] for mission in client.get("/missions", headers=alice).json()
    } == set(missions[1:])
    assert client.get("/assignments").status_code == 401
    assert client.get("/assignments", headers=alice).json() == []
    assert client.get("/assignments", headers=bob).json() == [accepted.json()]
    assert (
        next(
            a
            for a in client.get("/aircraft", headers=alice).json()
            if a["id"] == shared["id"]
        )["status"]
        == "reserved"
    )


@pytest.mark.parametrize("same_mission", [True, False])
def test_concurrent_acceptance_reserves_only_once(same_mission):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a migrated PostgreSQL test database")
    engine = create_engine(url, connect_args={"options": "-c lock_timeout=5000"})
    suffix = uuid.uuid4().hex[:10].upper()
    departure, arrival = "D" + suffix, "A" + suffix
    user_ids = [uuid.uuid4(), uuid.uuid4()]
    mission_ids = [uuid.uuid4(), uuid.uuid4()]
    aircraft_ids = [uuid.uuid4(), uuid.uuid4()]
    try:
        with Session(engine) as session:
            session.add_all(
                [
                    Airport(
                        identifier=departure, name="Departure", latitude=1, longitude=2
                    ),
                    Airport(
                        identifier=arrival, name="Arrival", latitude=3, longitude=4
                    ),
                    *(
                        User(
                            id=user_id,
                            username=f"u{suffix.lower()}{i}",
                            password_hash="hash",
                        )
                        for i, user_id in enumerate(user_ids)
                    ),
                ]
            )
            session.flush()
            session.add_all(
                [
                    *(
                        Pilot(id=uuid.uuid4(), user_id=user_id, name="Pilot")
                        for user_id in user_ids
                    ),
                    *(
                        Aircraft(
                            id=aircraft_id,
                            registration=f"T{suffix}{i}",
                            aircraft_type="C172",
                            airport_identifier=departure,
                            owner_user_id=user_ids[0],
                            status="available",
                        )
                        for i, aircraft_id in enumerate(aircraft_ids)
                    ),
                    *(
                        Mission(
                            id=mission_id,
                            reference=f"M{suffix}{i}",
                            title="Test",
                            kind="passenger",
                            departure_airport=departure,
                            arrival_airport=arrival,
                            reward_minor_units=100,
                            currency="CHF",
                            passenger_count=1,
                        )
                        for i, mission_id in enumerate(mission_ids)
                    ),
                ]
            )
            session.commit()

        barrier = threading.Barrier(2)

        def accept(index):
            with Session(engine) as session:
                barrier.wait(timeout=10)
                try:
                    assignments.accept_mission(
                        session,
                        user_ids[0],
                        mission_ids[0 if same_mission else index],
                        aircraft_ids[index if same_mission else 0],
                    )
                    return "accepted"
                except (
                    assignments.MissionUnavailable,
                    assignments.AircraftUnavailable,
                ):
                    return "unavailable"

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(accept, range(2)))
        assert sorted(results) == ["accepted", "unavailable"]
        with Session(engine) as session:
            rows = session.scalars(
                select(MissionAssignment).where(
                    MissionAssignment.mission_id.in_(mission_ids)
                )
            ).all()
            assert len(rows) == 1
            assert session.get(Aircraft, rows[0].aircraft_id).status == "reserved"
    finally:
        try:
            with Session(engine) as session:
                session.execute(
                    delete(MissionAssignment).where(
                        MissionAssignment.mission_id.in_(mission_ids)
                    )
                )
                session.execute(delete(Aircraft).where(Aircraft.id.in_(aircraft_ids)))
                session.execute(delete(Mission).where(Mission.id.in_(mission_ids)))
                session.execute(delete(Pilot).where(Pilot.user_id.in_(user_ids)))
                session.execute(delete(User).where(User.id.in_(user_ids)))
                session.execute(
                    delete(Airport).where(Airport.identifier.in_([departure, arrival]))
                )
                session.commit()
        finally:
            engine.dispose()
