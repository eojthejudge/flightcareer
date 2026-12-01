import pytest
from fastapi.testclient import TestClient

from main import app, sessions


@pytest.fixture(autouse=True)
def clear_sessions():
    sessions.clear()
    yield
    sessions.clear()


def valid_telemetry() -> dict:
    return {
        "timestamp": "2026-12-01T20:00:00Z",
        "aircraft_title": "Cessna 172 Skyhawk",
        "latitude": 47.1,
        "longitude": 8.4,
        "altitude_feet": 2000,
        "groundspeed_knots": 85,
        "fuel_percent": 72,
        "engine_running": True,
        "on_ground": False,
    }


def test_flight_session_accepts_and_updates_telemetry() -> None:
    with TestClient(app) as client:
        created = client.post(
            "/flight-sessions",
            json={"pilot_id": "poc-pilot", "initial_telemetry": valid_telemetry()},
        )
        assert created.status_code == 201
        session = created.json()
        assert session["pilot_id"] == "poc-pilot"
        assert session["sample_count"] == 1

        updated = client.post(
            f"/flight-sessions/{session['session_id']}/telemetry",
            json=valid_telemetry() | {"altitude_feet": 3000},
        )

    assert updated.status_code == 200
    assert updated.json()["sample_count"] == 2
    assert updated.json()["latest_telemetry"]["altitude_feet"] == 3000


def test_telemetry_rejects_out_of_range_fuel() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/flight-sessions",
            json={
                "pilot_id": "poc-pilot",
                "initial_telemetry": valid_telemetry() | {"fuel_percent": 120},
            },
        )

    assert response.status_code == 422


def test_telemetry_rejects_unknown_session() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/flight-sessions/00000000-0000-0000-0000-000000000001/telemetry",
            json=valid_telemetry(),
        )

    assert response.status_code == 404
