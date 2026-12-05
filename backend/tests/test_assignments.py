import json
import os
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, delete, event, select
from sqlalchemy.orm import Session

from app import assignments, flight_reviews, flights, reviews, submissions, telemetry
from app.database import get_session
from app.models import (
    Aircraft,
    Airport,
    FlightSession,
    FlightRecord,
    FlightReview,
    FlightSubmission,
    LedgerEntry,
    Mission,
    MissionAssignment,
    Pilot,
    TelemetrySummary,
    User,
)
from app.schemas import TelemetryBatch

TEST_TIME_ORIGIN = datetime(2026, 12, 2, 10, tzinfo=timezone.utc)
TEST_TIME_BASE = datetime.now(timezone.utc) - timedelta(seconds=5)


def sample(timestamp, latitude=46, longitude=7, registration="HB-OWN"):
    parsed_timestamp = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    sample_timestamp = TEST_TIME_BASE + (parsed_timestamp - TEST_TIME_ORIGIN)
    return {
        "timestamp": sample_timestamp.isoformat().replace("+00:00", "Z"),
        "aircraft_title": "C172",
        "aircraft_registration": registration,
        "payload_stations": [
            {"station_index": 1, "weight_kg": 75},
            {"station_index": 2, "weight_kg": 0},
        ],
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


def configure_payload(client, headers, aircraft_id):
    response = client.put(
        f"/aircraft/{aircraft_id}/payload-stations",
        headers=headers,
        json={"passenger_station_indexes": [1], "cargo_station_indexes": [2]},
    )
    assert response.status_code == 200


def flagged_flight(client, username="reviewpilot", company=False):
    _, headers = account(client, username)
    client.post("/pilots", headers=headers, json={"name": "Review Pilot"})
    mission_id = seed_offers(client)[0]
    generator = client.app.dependency_overrides[get_session]()
    try:
        session = next(generator)
        session.get(Mission, uuid.UUID(mission_id)).reward_minor_units = 101
        session.commit()
    finally:
        generator.close()
    company_record = None
    plane_payload = {
        "registration": f"HB-{username.upper()[:8]}",
        "aircraft_type": "C172",
        "airport_identifier": "LSZB",
    }
    if company:
        company_record = client.post(
            "/companies", headers=headers, json={"name": f"{username} Air"}
        ).json()
        plane_payload["company_id"] = company_record["id"]
    plane = client.post("/aircraft", headers=headers, json=plane_payload).json()
    configure_payload(client, headers, plane["id"])
    assignment = client.post(
        f"/missions/{mission_id}/accept",
        headers=headers,
        json={"aircraft_id": plane["id"]},
    ).json()
    flight = client.post(
        f"/assignments/{assignment['id']}/flight-session", headers=headers
    ).json()
    samples = [
        sample("2026-12-02T10:00:00Z", 46, 7, plane["registration"]),
        sample("2026-12-02T10:05:00Z", 46, 7.5, plane["registration"])
        | {"on_ground": False},
        sample("2026-12-02T10:06:00Z", 46, 8, plane["registration"]),
    ]
    assert (
        client.post(
            f"/flight-sessions/{flight['id']}/telemetry",
            headers=headers,
            json={"version": 1, "samples": samples},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/flight-sessions/{flight['id']}/submit", headers=headers
        ).status_code
        == 200
    )
    return headers, company_record, plane, flight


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
    assignment_overview = client.get("/assignments", headers=bob).json()
    assert len(assignment_overview) == 1
    assert (
        assignment_overview[0]
        | {
            "mission_reference": "TEST-0",
            "title": "Test",
            "kind": "passenger",
            "departure_airport": "LSZB",
            "arrival_airport": "LSZA",
            "reward_minor_units": 100,
            "currency": "CHF",
            "aircraft_registration": "HB-ALP",
            "flight_session_id": None,
            "flight_status": None,
        }
        == assignment_overview[0]
    )
    assert {
        key: assignment_overview[0][key]
        for key in ("mission_id", "pilot_id", "aircraft_id")
    } == {
        key: accepted.json()[key] for key in ("mission_id", "pilot_id", "aircraft_id")
    }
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
    configure_payload(client, alice, aircraft["id"])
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
    overview = client.get("/assignments", headers=alice).json()[0]
    assert overview["flight_session_id"] == flight["id"]
    assert overview["flight_status"] == "created"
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


def test_first_telemetry_requires_valid_preflight(client):
    _, alice = account(client, "alice")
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
    configure_payload(client, alice, aircraft["id"])
    assignment = client.post(
        f"/missions/{mission_id}/accept",
        headers=alice,
        json={"aircraft_id": aircraft["id"]},
    ).json()
    flight = client.post(
        f"/assignments/{assignment['id']}/flight-session", headers=alice
    ).json()
    url = f"/flight-sessions/{flight['id']}/telemetry"
    assert (
        client.get(f"/flight-sessions/{flight['id']}/preflight-config").status_code
        == 401
    )
    preflight_config = client.get(
        f"/flight-sessions/{flight['id']}/preflight-config", headers=alice
    )
    assert preflight_config.status_code == 200
    assert preflight_config.json()["aircraft_registration"] == "HB-OWN"
    assert preflight_config.json()["passenger_station_indexes"] == [1]
    assert preflight_config.json()["cargo_station_indexes"] == [2]

    stale = sample("2026-12-02T10:00:00Z")
    stale["timestamp"] = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    invalid_samples = [
        (stale, "current"),
        (sample("2026-12-02T10:00:00Z", registration="OTHER"), "does not match"),
        (sample("2026-12-02T10:00:00Z") | {"on_ground": False}, "on the ground"),
        (sample("2026-12-02T10:00:00Z", latitude=46.1), "within 3 nautical miles"),
        (
            sample("2026-12-02T10:00:00Z")
            | {
                "payload_stations": [
                    {"station_index": 1, "weight_kg": 0},
                    {"station_index": 2, "weight_kg": 0},
                ]
            },
            "Expected 1 passengers",
        ),
        (
            sample("2026-12-02T10:00:00Z")
            | {
                "payload_stations": [
                    {"station_index": 1, "weight_kg": 75},
                ]
            },
            "one weight reading for every configured payload station",
        ),
    ]
    for telemetry_sample, expected_detail in invalid_samples:
        response = client.post(
            url,
            headers=alice,
            json={"version": 1, "samples": [telemetry_sample]},
        )
        assert response.status_code == 409
        assert expected_detail in response.json()["detail"]
        assert (
            client.get(f"/flight-sessions/{flight['id']}", headers=alice).json()[
                "status"
            ]
            == "created"
        )
        assert client.get("/aircraft", headers=alice).json()[0]["status"] == "reserved"
        assert client.get(url, headers=alice).status_code == 404

    accepted = client.post(
        url,
        headers=alice,
        json={
            "version": 1,
            "samples": [sample("2026-12-02T10:00:00Z", registration="hb-own")],
        },
    )
    assert accepted.status_code == 200
    assert accepted.json()["sample_count"] == 1
    assert accepted.json()["first_sample"]["aircraft_registration"] == "HB-OWN"
    assert (
        client.get(f"/flight-sessions/{flight['id']}", headers=alice).json()["status"]
        == "in_progress"
    )
    assert client.get("/aircraft", headers=alice).json()[0]["status"] == "in_flight"


def test_cargo_preflight_requires_mission_weight(client):
    _, alice = account(client, "alice")
    client.post("/pilots", headers=alice, json={"name": "Alice"})
    mission_id = seed_offers(client)[0]
    generator = client.app.dependency_overrides[get_session]()
    try:
        session = next(generator)
        mission = Mission(
            reference="CARGO-250",
            title="250 kg cargo",
            kind="cargo",
            departure_airport="LSZB",
            arrival_airport="LSZA",
            reward_minor_units=100,
            currency="CHF",
            cargo_kg=Decimal("250.00"),
        )
        session.add(mission)
        session.commit()
        mission_id = str(mission.id)
    finally:
        generator.close()

    aircraft = client.post(
        "/aircraft",
        headers=alice,
        json={
            "registration": "HB-CARGO",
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
    config_url = f"/flight-sessions/{flight['id']}/preflight-config"
    assert client.get(config_url, headers=alice).json()["cargo_station_indexes"] == []
    configure_payload(client, alice, aircraft["id"])
    assert client.get(config_url, headers=alice).json()["cargo_station_indexes"] == [2]
    underloaded = sample("2026-12-02T10:00:00Z") | {
        "aircraft_registration": aircraft["registration"],
        "payload_stations": [
            {"station_index": 1, "weight_kg": 0},
            {"station_index": 2, "weight_kg": 200},
        ],
    }
    response = client.post(
        url, headers=alice, json={"version": 1, "samples": [underloaded]}
    )
    assert response.status_code == 409
    assert "Expected 250 kg cargo" in response.json()["detail"]
    assert (
        client.get(f"/flight-sessions/{flight['id']}", headers=alice).json()["status"]
        == "created"
    )

    loaded = underloaded | {
        "payload_stations": [
            {"station_index": 1, "weight_kg": 0},
            {"station_index": 2, "weight_kg": 250.5},
        ]
    }
    response = client.post(url, headers=alice, json={"version": 1, "samples": [loaded]})
    assert response.status_code == 200
    assert (
        client.get(f"/flight-sessions/{flight['id']}", headers=alice).json()["status"]
        == "in_progress"
    )
    assert (
        client.put(
            f"/aircraft/{aircraft['id']}/payload-stations",
            headers=alice,
            json={"passenger_station_indexes": [1], "cargo_station_indexes": [3]},
        ).status_code
        == 409
    )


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
    configure_payload(client, alice, aircraft["id"])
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
    second = sample("2026-12-02T10:00:01Z", latitude=46.0001)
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
    "scenario",
    [
        "normal",
        "suspicious",
        "legacy",
        "implausible_speed",
        "ground_overspeed",
        "unknown_speed",
    ],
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
    configure_payload(client, alice, aircraft["id"])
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

    start = sample("2026-12-02T10:00:00Z", 46, 7)
    if scenario == "ground_overspeed":
        start["groundspeed_knots"] = 251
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
        if scenario == "implausible_speed":
            overhead["groundspeed_knots"] = 2000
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
    if scenario in ("legacy", "unknown_speed"):
        generator = client.app.dependency_overrides[get_session]()
        try:
            session = next(generator)
            summary = session.get(TelemetrySummary, uuid.UUID(flight["id"]))
            if scenario == "legacy":
                summary.airborne_seen = None
            else:
                summary.implausible_speed_seen = None
            session.commit()
        finally:
            generator.close()
    if scenario == "normal":
        generator = client.app.dependency_overrides[get_session]()
        try:
            session = next(generator)
            session.get(Aircraft, uuid.UUID(aircraft["id"])).status = "maintenance"
            session.commit()
        finally:
            generator.close()
        assert client.post(url, headers=alice).status_code == 409
        assert client.get(flight_url, headers=alice).json()["status"] == "in_progress"
        assert client.get("/ledger", headers=alice).json() == []
        assert client.get("/flight-records", headers=alice).json() == []
        generator = client.app.dependency_overrides[get_session]()
        try:
            session = next(generator)
            session.get(Aircraft, uuid.UUID(aircraft["id"])).status = "in_flight"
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
                "no_airborne_sample",
                "telemetry_gaps",
                "position_jumps",
            ],
            "legacy": ["airborne_history_incomplete"],
            "implausible_speed": ["implausible_speed"],
            "ground_overspeed": ["implausible_speed"],
            "unknown_speed": ["speed_history_incomplete"],
        }[scenario]
    )
    assert client.post(url, headers=alice).json() == submission
    expected_status = "accepted" if scenario == "normal" else "submitted"
    assert client.get(flight_url, headers=alice).json()["status"] == expected_status
    plane = client.get("/aircraft", headers=alice).json()[0]
    assert plane["status"] == ("available" if scenario == "normal" else "in_flight")
    assert plane["airport_identifier"] == ("LSZA" if scenario == "normal" else "LSZB")
    ledger = client.get("/ledger", headers=alice).json()
    assert len(ledger) == (1 if scenario == "normal" else 0)
    if scenario == "normal":
        assert ledger[0]["amount_minor_units"] == 100
        assert ledger[0]["currency"] == "CHF"
        assert client.get("/balances", headers=alice).json() == [
            {"currency": "CHF", "amount_minor_units": 100}
        ]
        assert (
            client.get("/flight-records", headers=alice).json()[0]["flight_session_id"]
            == flight["id"]
        )
    assert client.get("/ledger", headers=bob).json() == []
    assert client.get("/flight-records", headers=bob).json() == []
    assert (
        client.post(
            telemetry_url,
            headers=alice,
            json={"version": 1, "samples": [sample("2026-12-02T10:06:00Z", 46, 8)]},
        ).status_code
        == 409
    )


@pytest.mark.parametrize("flagged", [True, False])
def test_concurrent_flight_session_creation_is_idempotent(flagged, monkeypatch, capsys):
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
                        identifier=arrival,
                        name="Arrival",
                        latitude=3 if flagged else 1,
                        longitude=4 if flagged else 2.1,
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
                        passenger_station_indexes=[1],
                        cargo_station_indexes=[2],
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
            {
                "version": 1,
                "samples": [
                    sample("2026-12-02T10:00:00Z", 1, 2, f"T{suffix}")
                    if flagged
                    else sample("2026-12-02T10:00:00Z", 1, 2, f"T{suffix}")
                ],
            }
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
                    {
                        "version": 1,
                        "samples": (
                            [sample("2026-12-02T10:00:01Z", 3, 4, f"T{suffix}")]
                            if flagged
                            else [
                                sample("2026-12-02T10:00:30Z", 1, 2.05, f"T{suffix}")
                                | {"on_ground": False},
                                sample("2026-12-02T10:01:00Z", 1, 2.1, f"T{suffix}"),
                            ]
                        ),
                    }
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
        with Session(engine) as session:
            assert session.get(FlightSession, flight_id).status == (
                "submitted" if flagged else "accepted"
            )
            ledger = session.scalars(
                select(LedgerEntry).where(LedgerEntry.flight_session_id == flight_id)
            ).all()
            assert len(ledger) == (0 if flagged else 1)
            if not flagged:
                assert ledger[0].amount_minor_units == 100

        monkeypatch.setattr(
            reviews, "create_database_engine", lambda: create_engine(url)
        )

        def run(*args):
            monkeypatch.setattr(sys, "argv", ["reviews", *args])
            return reviews.main()

        assert run("list") == 0
        queue = json.loads(capsys.readouterr().out)
        matches = [item for item in queue if item["flight_id"] == str(flight_id)]
        assert len(matches) == (1 if flagged else 0)
        if flagged:
            assert "position_jumps" in matches[0]["review_reasons"]
        assert run("show", str(flight_id)) == 0
        evidence = json.loads(capsys.readouterr().out)
        assert evidence["user"]["id"] == str(user_id)
        assert evidence["flight"]["status"] == ("submitted" if flagged else "accepted")
        if flagged:
            barrier = threading.Barrier(2)

            def decide_concurrently():
                with Session(engine) as session:
                    barrier.wait(timeout=10)
                    review = flight_reviews.decide(
                        session,
                        flight_id,
                        "accepted",
                        "Concurrent Operator",
                        "Concurrent review",
                    )
                    return review.decision, review.reviewed_by, review.reviewed_at

            with ThreadPoolExecutor(max_workers=2) as executor:
                concurrent_reviews = list(
                    executor.map(lambda _: decide_concurrently(), range(2))
                )
            assert concurrent_reviews[0] == concurrent_reviews[1]
            assert (
                run(
                    "decide",
                    str(flight_id),
                    "accept",
                    "--reviewer",
                    "Operations",
                    "--reason",
                    "Reviewed test evidence",
                )
                == 0
            )
            decision = json.loads(capsys.readouterr().out)
            assert decision["decision"] == "accepted"
            assert decision["reviewed_by"] == "Concurrent Operator"
            with Session(engine) as session:
                assert session.get(FlightSession, flight_id).status == "accepted"
                assert (
                    len(
                        session.scalars(
                            select(LedgerEntry).where(
                                LedgerEntry.flight_session_id == flight_id
                            )
                        ).all()
                    )
                    == 1
                )
            assert run("list") == 0
            assert all(
                item["flight_id"] != str(flight_id)
                for item in json.loads(capsys.readouterr().out)
            )
            assert run("show", str(flight_id)) == 0
            assert json.loads(capsys.readouterr().out)["review"] == decision
        assert run("show", str(uuid.uuid4())) == 1
        assert "not found" in capsys.readouterr().err
        with pytest.raises(SystemExit) as exc:
            run("list", "--limit", "0")
        assert exc.value.code == 2
        capsys.readouterr()
    finally:
        try:
            with Session(engine) as session:
                session.execute(
                    delete(FlightReview).where(
                        FlightReview.flight_session_id.in_(
                            select(FlightSession.id).where(
                                FlightSession.assignment_id == assignment_id
                            )
                        )
                    )
                )
                session.execute(
                    delete(LedgerEntry).where(
                        LedgerEntry.flight_session_id.in_(
                            select(FlightSession.id).where(
                                FlightSession.assignment_id == assignment_id
                            )
                        )
                    )
                )
                session.execute(
                    delete(FlightRecord).where(
                        FlightRecord.flight_session_id.in_(
                            select(FlightSession.id).where(
                                FlightSession.assignment_id == assignment_id
                            )
                        )
                    )
                )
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


@pytest.mark.parametrize("reward", [101, 1])
def test_company_reward_split_and_member_visibility(client, reward):
    _, owner = account(client, "alice")
    _, pilot = account(client, "bob")
    _, outsider = account(client, "charlie")
    mission_id = seed_offers(client)[0]
    generator = client.app.dependency_overrides[get_session]()
    try:
        session = next(generator)
        session.get(Mission, uuid.UUID(mission_id)).reward_minor_units = reward
        session.commit()
    finally:
        generator.close()
    client.post("/pilots", headers=pilot, json={"name": "Bob"})
    company = client.post("/companies", headers=owner, json={"name": "Airline"}).json()
    assert (
        client.post(
            f"/companies/{company['id']}/members",
            headers=owner,
            json={"username": "bob"},
        ).status_code
        == 201
    )
    plane = client.post(
        "/aircraft",
        headers=owner,
        json={
            "registration": "HB-ALP",
            "aircraft_type": "C172",
            "airport_identifier": "LSZB",
            "company_id": company["id"],
        },
    ).json()
    configure_payload(client, owner, plane["id"])
    assignment = client.post(
        f"/missions/{mission_id}/accept",
        headers=pilot,
        json={"aircraft_id": plane["id"]},
    ).json()
    flight = client.post(
        f"/assignments/{assignment['id']}/flight-session", headers=pilot
    ).json()
    samples = [
        sample("2026-12-02T10:00:00Z", 46, 7, plane["registration"]),
        sample("2026-12-02T10:01:00Z", 46, 7.5, plane["registration"])
        | {"on_ground": False},
        sample("2026-12-02T10:02:00Z", 46, 8, plane["registration"]),
    ]
    assert (
        client.post(
            f"/flight-sessions/{flight['id']}/telemetry",
            headers=pilot,
            json={"version": 1, "samples": samples},
        ).status_code
        == 200
    )
    url = f"/flight-sessions/{flight['id']}/submit"
    if reward == 101:

        def fail_ledger(mapper, connection, target):
            raise RuntimeError("simulated ledger failure")

        event.listen(LedgerEntry, "before_insert", fail_ledger)
        try:
            with pytest.raises(RuntimeError, match="simulated ledger failure"):
                client.post(url, headers=pilot)
        finally:
            event.remove(LedgerEntry, "before_insert", fail_ledger)
        assert (
            client.get(f"/flight-sessions/{flight['id']}", headers=pilot).json()[
                "status"
            ]
            == "in_progress"
        )
        assert client.get("/flight-records", headers=pilot).json() == []
        assert client.get("/ledger", headers=pilot).json() == []
        assert (
            client.get(f"/companies/{company['id']}/ledger", headers=pilot).json() == []
        )
        assert client.get("/aircraft", headers=owner).json()[0]["status"] == "in_flight"
    assert client.post(url, headers=pilot).status_code == 200
    assert client.post(url, headers=pilot).status_code == 200
    pilot_entries = client.get("/ledger", headers=pilot).json()
    company_url = f"/companies/{company['id']}/ledger"
    entries = client.get(company_url, headers=owner).json()
    assert len(entries) == 1
    assert entries[0]["amount_minor_units"] == reward - reward // 5
    assert len(pilot_entries) == (1 if reward // 5 else 0)
    if pilot_entries:
        assert pilot_entries[0]["amount_minor_units"] == reward // 5
    assert client.get(company_url, headers=pilot).json() == entries
    assert client.get(company_url, headers=outsider).status_code == 404
    assert (
        client.get(f"/companies/{company['id']}/balances", headers=outsider).status_code
        == 404
    )
    assert client.get("/ledger").status_code == 401
    assert client.get(f"/companies/{company['id']}/balances", headers=pilot).json() == [
        {"currency": "CHF", "amount_minor_units": reward - reward // 5}
    ]
    assert client.get("/ledger", headers=owner).json() == []
    assert (
        client.get("/flight-records", headers=pilot).json()[0]["flight_session_id"]
        == flight["id"]
    )
    assert (
        client.get("/aircraft", headers=owner).json()[0]["airport_identifier"] == "LSZA"
    )


@pytest.mark.parametrize("decision", ["accepted", "rejected"])
def test_operator_decisions_are_audited_and_idempotent(client, decision):
    headers, company, _, flight = flagged_flight(
        client, f"review{decision}", company=True
    )
    expected = decision
    generator = client.app.dependency_overrides[get_session]()
    try:
        session = next(generator)
        audit = flight_reviews.decide(
            session,
            uuid.UUID(flight["id"]),
            decision,
            "Chief Pilot",
            "Checked telemetry evidence",
        )
        retry = flight_reviews.decide(
            session,
            uuid.UUID(flight["id"]),
            decision,
            "Different operator",
            "Different retry payload",
        )
        assert retry is audit
        opposite = "rejected" if decision == "accepted" else "accepted"
        with pytest.raises(flight_reviews.DecisionConflict):
            flight_reviews.decide(
                session,
                uuid.UUID(flight["id"]),
                opposite,
                "Chief Pilot",
                "Conflicting outcome",
            )
        with pytest.raises(flight_reviews.FlightNotFound):
            flight_reviews.decide(
                session, uuid.uuid4(), "accepted", "Chief Pilot", "No flight"
            )
        assert audit.decision == decision
        assert audit.reviewed_by == "Chief Pilot"
        assert audit.reason == "Checked telemetry evidence"
    finally:
        generator.close()

    assert (
        client.get(f"/flight-sessions/{flight['id']}", headers=headers).json()["status"]
        == expected
    )
    plane = client.get("/aircraft", headers=headers).json()[0]
    assert plane["airport_identifier"] == "LSZA"
    assert plane["status"] == "available"
    company_ledger = client.get(
        f"/companies/{company['id']}/ledger", headers=headers
    ).json()
    assert [entry["amount_minor_units"] for entry in company_ledger] == (
        [81] if decision == "accepted" else []
    )
    assert [
        entry["amount_minor_units"]
        for entry in client.get("/ledger", headers=headers).json()
    ] == ([20] if decision == "accepted" else [])
    assert [
        record["flight_session_id"]
        for record in client.get("/flight-records", headers=headers).json()
    ] == ([flight["id"]] if decision == "accepted" else [])
    generator = client.app.dependency_overrides[get_session]()
    try:
        session = next(generator)
        review = session.get(FlightReview, uuid.UUID(flight["id"]))
        assert review.decision == expected
        assert review.reviewed_by == "Chief Pilot"
    finally:
        generator.close()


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
