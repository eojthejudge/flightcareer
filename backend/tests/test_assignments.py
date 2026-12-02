import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import Session

from app import assignments, flights, submissions, telemetry
from app.database import get_session
from app.models import (
    Aircraft,
    Airport,
    FlightSession,
    FlightSubmission,
    Mission,
    MissionAssignment,
    Pilot,
    TelemetrySummary,
    User,
)
from app.schemas import TelemetryBatch


def sample(timestamp, latitude=46.91, longitude=7.5):
    return {
        "timestamp": timestamp,
        "aircraft_title": "C172",
        "latitude": latitude,
        "longitude": longitude,
        "altitude_feet": 2000,
        "groundspeed_knots": 0,
        "fuel_percent": 80,
        "engine_running": True,
        "on_ground": True,
    }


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
    flight_url = f"/assignments/{accepted.json()['id']}/flight-session"
    assert client.post(flight_url, headers=alice).status_code == 404
    assert client.post(flight_url, headers=bob).status_code == 201


def test_flight_session_creation_and_ownership(client):
    _, alice = account(client, "alice")
    _, bob = account(client, "bob")
    mission_id = seed_offers(client)[0]
    client.post("/pilots", headers=alice, json={"name": "Alice"})
    aircraft = client.post(
        "/aircraft",
        headers=alice,
        json={
            "registration": "HB-OWN",
            "aircraft_type": "C172",
            "airport_identifier": "LSZB",
        },
    ).json()
    assignment = client.post(
        f"/missions/{mission_id}/accept",
        headers=alice,
        json={"aircraft_id": aircraft["id"]},
    ).json()
    endpoint = f"/assignments/{assignment['id']}/flight-session"
    assert client.post(endpoint).status_code == 401
    assert client.post(endpoint, headers=bob).status_code == 404
    assert (
        client.post(
            f"/assignments/{uuid.uuid4()}/flight-session", headers=alice
        ).status_code
        == 404
    )

    generator = client.app.dependency_overrides[get_session]()
    try:
        session = next(generator)
        plane = session.get(Aircraft, uuid.UUID(aircraft["id"]))
        plane.status = "maintenance"
        session.commit()
        assert client.post(endpoint, headers=alice).status_code == 409
        assert session.scalar(select(FlightSession)) is None
        plane.status = "reserved"
        plane.airport_identifier = "LSZA"
        session.commit()
        assert client.post(endpoint, headers=alice).status_code == 409
        plane.airport_identifier = "LSZB"
        session.commit()
    finally:
        generator.close()

    created = client.post(endpoint, headers=alice)
    assert created.status_code == 201
    flight = created.json()
    assert flight["assignment_id"] == assignment["id"]
    assert flight["status"] == "created"
    assert flight["created_at"].endswith("Z")
    assert client.get("/aircraft", headers=alice).json()[0]["status"] == "reserved"
    generator = client.app.dependency_overrides[get_session]()
    try:
        session = next(generator)
        session.get(Aircraft, uuid.UUID(aircraft["id"])).status = "in_flight"
        session.commit()
    finally:
        generator.close()
    retry = client.post(endpoint, headers=alice)
    assert retry.status_code == 200
    assert retry.json() == flight
    url = f"/flight-sessions/{flight['id']}"
    assert client.get(url).status_code == 401
    assert client.get(url, headers=bob).status_code == 404
    assert client.get(url, headers=alice).json() == flight
    assert (
        client.get(f"/flight-sessions/{uuid.uuid4()}", headers=alice).status_code == 404
    )
    assert client.get("/aircraft", headers=alice).json()[0]["status"] == "in_flight"


def test_telemetry_order_ownership_and_review_flags(client):
    _, alice = account(client, "alice")
    _, bob = account(client, "bob")
    mission_id = seed_offers(client)[0]
    client.post("/pilots", headers=alice, json={"name": "Alice"})
    aircraft = client.post(
        "/aircraft",
        headers=alice,
        json={
            "registration": "HB-OWN",
            "aircraft_type": "C172",
            "airport_identifier": "LSZB",
        },
    ).json()
    assignment = client.post(
        f"/missions/{mission_id}/accept",
        headers=alice,
        json={"aircraft_id": aircraft["id"]},
    ).json()
    flight = client.post(
        f"/assignments/{assignment['id']}/flight-session", headers=alice
    ).json()
    url = f"/flight-sessions/{flight['id']}/telemetry"
    first = sample("2026-12-02T10:00:00Z")
    second = sample("2026-12-02T10:00:01Z", latitude=46.9101)
    batch = {"version": 1, "samples": [first, second]}
    assert client.post(url, json=batch).status_code == 401
    assert client.post(url, headers=bob, json=batch).status_code == 404
    assert client.get(url, headers=alice).status_code == 404
    assert (
        client.post(
            url, headers=alice, json={"version": 2, "samples": [first]}
        ).status_code
        == 422
    )
    assert (
        client.post(
            url, headers=alice, json={"version": True, "samples": [first]}
        ).status_code
        == 422
    )
    assert (
        client.post(url, headers=alice, json={"version": 1, "samples": []}).status_code
        == 422
    )
    assert (
        client.post(
            url, headers=alice, json={"version": 1, "samples": [second, first]}
        ).status_code
        == 422
    )
    assert (
        client.post(
            url,
            headers=alice,
            json={
                "version": 1,
                "samples": [first | {"timestamp": "2026-12-02T10:00:00"}],
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            url,
            headers=alice,
            json={"version": 1, "samples": [first | {"on_ground": "yes"}]},
        ).status_code
        == 422
    )
    assert (
        client.post(
            url,
            headers=alice,
            json={"version": 1, "samples": [first | {"fuel_percent": 101}]},
        ).status_code
        == 422
    )
    assert (
        client.post(
            url, headers=alice, json={"version": 1, "samples": [first] * 101}
        ).status_code
        == 422
    )

    generator = client.app.dependency_overrides[get_session]()
    try:
        session = next(generator)
        plane = session.get(Aircraft, uuid.UUID(aircraft["id"]))
        plane.status = "maintenance"
        session.commit()
        assert client.post(url, headers=alice, json=batch).status_code == 409
        assert client.get(url, headers=alice).status_code == 404
        assert (
            client.get(f"/flight-sessions/{flight['id']}", headers=alice).json()[
                "status"
            ]
            == "created"
        )
        plane.status = "reserved"
        session.commit()
    finally:
        generator.close()

    response = client.post(url, headers=alice, json=batch)
    assert response.status_code == 200
    assert response.json()["sample_count"] == 2
    assert response.json()["gap_count"] == 0
    assert response.json()["jump_count"] == 0
    assert (
        client.get(f"/flight-sessions/{flight['id']}", headers=alice).json()["status"]
        == "in_progress"
    )
    assert client.get("/aircraft", headers=alice).json()[0]["status"] == "in_flight"
    assert client.post(url, headers=alice, json=batch).status_code == 409
    assert client.get(url, headers=alice).json() == response.json()
    assert client.get(url, headers=bob).status_code == 404

    gap = sample("2026-12-02T10:03:00Z", latitude=46.9101)
    jump = sample("2026-12-02T10:03:01Z", latitude=48)
    response = client.post(
        url, headers=alice, json={"version": 1, "samples": [gap, jump]}
    )
    summary = response.json()
    assert response.status_code == 200
    assert summary["sample_count"] == 4
    assert summary["first_sample"] == first
    assert summary["latest_sample"] == jump
    assert summary["gap_count"] == 1
    assert summary["jump_count"] == 1
    assert summary["first_gap"]["from_sample"] == second
    assert summary["first_gap"]["to_sample"] == gap
    assert summary["first_jump"]["from_sample"] == gap
    assert summary["first_jump"]["to_sample"] == jump

    generator = client.app.dependency_overrides[get_session]()
    try:
        session = next(generator)
        session.get(FlightSession, uuid.UUID(flight["id"])).status = "submitted"
        session.commit()
    finally:
        generator.close()
    assert (
        client.post(
            url,
            headers=alice,
            json={"version": 1, "samples": [sample("2026-12-02T10:03:02Z")]},
        ).status_code
        == 409
    )
    assert client.get(url, headers=alice).json() == summary


@pytest.mark.parametrize(
    "scenario", ["normal", "suspicious", "legacy", "airborne_start"]
)
def test_submission_validates_arrival_and_preserves_review_evidence(client, scenario):
    _, alice = account(client, "alice")
    _, bob = account(client, "bob")
    mission_id = seed_offers(client)[0]
    client.post("/pilots", headers=alice, json={"name": "Alice"})
    aircraft = client.post(
        "/aircraft",
        headers=alice,
        json={
            "registration": "HB-OWN",
            "aircraft_type": "C172",
            "airport_identifier": "LSZB",
        },
    ).json()
    assignment = client.post(
        f"/missions/{mission_id}/accept",
        headers=alice,
        json={"aircraft_id": aircraft["id"]},
    ).json()
    flight = client.post(
        f"/assignments/{assignment['id']}/flight-session", headers=alice
    ).json()
    flight_url = f"/flight-sessions/{flight['id']}"
    url = f"{flight_url}/submit"
    telemetry_url = f"{flight_url}/telemetry"
    assert client.post(url).status_code == 401
    assert client.post(url, headers=bob).status_code == 404
    assert client.post(url, headers=alice).status_code == 409

    start = sample("2026-12-02T10:00:00Z", 46.1 if scenario == "suspicious" else 46, 7)
    if scenario == "airborne_start":
        start["on_ground"] = False
    assert (
        client.post(
            telemetry_url, headers=alice, json={"version": 1, "samples": [start]}
        ).status_code
        == 200
    )
    assert client.post(url, headers=alice).status_code == 409
    middle = sample(
        "2026-12-02T10:05:00Z" if scenario == "suspicious" else "2026-12-02T10:01:00Z",
        46,
        7.5,
    )
    middle["on_ground"] = scenario == "suspicious"
    end = sample(
        "2026-12-02T10:05:01Z" if scenario == "suspicious" else "2026-12-02T10:02:01Z",
        46,
        8,
    )
    assert (
        client.post(
            telemetry_url, headers=alice, json={"version": 1, "samples": [middle]}
        ).status_code
        == 200
    )
    if scenario != "suspicious":
        assert client.post(url, headers=alice).status_code == 409
        overhead = sample("2026-12-02T10:02:00Z", 46, 8) | {"on_ground": False}
        assert (
            client.post(
                telemetry_url,
                headers=alice,
                json={"version": 1, "samples": [overhead]},
            ).status_code
            == 200
        )
        response = client.post(url, headers=alice)
        assert response.status_code == 409
        assert "on the ground" in response.json()["detail"]
    assert (
        client.post(
            telemetry_url, headers=alice, json={"version": 1, "samples": [end]}
        ).status_code
        == 200
    )
    if scenario == "legacy":
        generator = client.app.dependency_overrides[get_session]()
        try:
            session = next(generator)
            session.get(TelemetrySummary, uuid.UUID(flight["id"])).airborne_seen = None
            session.commit()
        finally:
            generator.close()
    response = client.post(url, headers=alice)
    assert response.status_code == 200
    submission = response.json()
    assert submission["flight_session_id"] == flight["id"]
    assert submission["arrival_distance_nm"] == 0
    assert (
        submission["review_reasons"]
        == {
            "normal": [],
            "suspicious": [
                "departure_too_far",
                "no_airborne_sample",
                "telemetry_gaps",
                "position_jumps",
            ],
            "legacy": ["airborne_history_incomplete"],
            "airborne_start": ["departure_not_on_ground"],
        }[scenario]
    )
    assert client.post(url, headers=alice).json() == submission
    assert client.get(flight_url, headers=alice).json()["status"] == "submitted"
    assert client.get("/aircraft", headers=alice).json()[0]["status"] == "in_flight"
    assert (
        client.post(
            telemetry_url,
            headers=alice,
            json={"version": 1, "samples": [sample("2026-12-02T10:06:00Z", 46, 8)]},
        ).status_code
        == 409
    )


def test_concurrent_flight_session_creation_is_idempotent():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a migrated PostgreSQL test database")
    engine = create_engine(url, connect_args={"options": "-c lock_timeout=5000"})
    suffix = uuid.uuid4().hex[:10].upper()
    departure, arrival = "D" + suffix, "A" + suffix
    user_id, pilot_id, aircraft_id, mission_id, assignment_id = (
        uuid.uuid4() for _ in range(5)
    )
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
                    User(
                        id=user_id, username=f"u{suffix.lower()}", password_hash="hash"
                    ),
                ]
            )
            session.flush()
            session.add_all(
                [
                    Pilot(id=pilot_id, user_id=user_id, name="Pilot"),
                    Aircraft(
                        id=aircraft_id,
                        registration=f"T{suffix}",
                        aircraft_type="C172",
                        airport_identifier=departure,
                        owner_user_id=user_id,
                        status="reserved",
                    ),
                    Mission(
                        id=mission_id,
                        reference=f"M{suffix}",
                        title="Test",
                        kind="passenger",
                        departure_airport=departure,
                        arrival_airport=arrival,
                        reward_minor_units=100,
                        currency="CHF",
                        passenger_count=1,
                    ),
                ]
            )
            session.flush()
            session.add(
                MissionAssignment(
                    id=assignment_id,
                    mission_id=mission_id,
                    pilot_id=pilot_id,
                    aircraft_id=aircraft_id,
                )
            )
            session.commit()

        barrier = threading.Barrier(2)

        def create():
            with Session(engine) as session:
                barrier.wait(timeout=10)
                flight, created = flights.create_flight_session(
                    session, user_id, assignment_id
                )
                return flight.id, created

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: create(), range(2)))
        assert results[0][0] == results[1][0]
        assert sorted(created for _, created in results) == [False, True]
        flight_id = results[0][0]
        barrier = threading.Barrier(2)
        batch = TelemetryBatch.model_validate(
            {"version": 1, "samples": [sample("2026-12-02T10:00:00Z")]}
        )

        def upload():
            with Session(engine) as session:
                barrier.wait(timeout=10)
                try:
                    telemetry.ingest(session, user_id, flight_id, batch)
                    return "accepted"
                except telemetry.OutOfOrder:
                    return "out_of_order"

        with ThreadPoolExecutor(max_workers=2) as executor:
            uploads = list(executor.map(lambda _: upload(), range(2)))
        assert sorted(uploads) == ["accepted", "out_of_order"]
        with Session(engine) as session:
            assert session.get(TelemetrySummary, flight_id).sample_count == 1
            telemetry.ingest(
                session,
                user_id,
                flight_id,
                TelemetryBatch.model_validate(
                    {"version": 1, "samples": [sample("2026-12-02T10:00:01Z", 3, 4)]}
                ),
            )
        barrier = threading.Barrier(2)

        def submit():
            with Session(engine) as session:
                barrier.wait(timeout=10)
                result = submissions.submit(session, user_id, flight_id)
                return result.flight_session_id, result.submitted_at

        with ThreadPoolExecutor(max_workers=2) as executor:
            submissions_result = list(executor.map(lambda _: submit(), range(2)))
        assert submissions_result[0] == submissions_result[1]
    finally:
        try:
            with Session(engine) as session:
                session.execute(
                    delete(FlightSubmission).where(
                        FlightSubmission.flight_session_id.in_(
                            select(FlightSession.id).where(
                                FlightSession.assignment_id == assignment_id
                            )
                        )
                    )
                )
                session.execute(
                    delete(TelemetrySummary).where(
                        TelemetrySummary.flight_session_id.in_(
                            select(FlightSession.id).where(
                                FlightSession.assignment_id == assignment_id
                            )
                        )
                    )
                )
                session.execute(
                    delete(FlightSession).where(
                        FlightSession.assignment_id == assignment_id
                    )
                )
                session.execute(
                    delete(MissionAssignment).where(
                        MissionAssignment.id == assignment_id
                    )
                )
                session.execute(delete(Aircraft).where(Aircraft.id == aircraft_id))
                session.execute(delete(Mission).where(Mission.id == mission_id))
                session.execute(delete(Pilot).where(Pilot.id == pilot_id))
                session.execute(delete(User).where(User.id == user_id))
                session.execute(
                    delete(Airport).where(Airport.identifier.in_([departure, arrival]))
                )
                session.commit()
        finally:
            engine.dispose()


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
