import os
import sys
import uuid

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, delete
from sqlalchemy.orm import Session

from app import missions as mission_command
from app.models import Airport, Mission
from app.schemas import MissionCreate


@pytest.mark.parametrize(
    "changes",
    [
        {"arrival_airport": "LSZB"},
        {"passenger_count": None},
        {"passenger_count": 0},
        {"cargo_kg": "12.5"},
        {"reward_minor_units": 0},
        {"currency": "US"},
        {"kind": "cargo", "passenger_count": None, "cargo_kg": "1.234"},
    ],
)
def test_invalid_mission_offers_are_rejected(changes):
    values = {
        "reference": "CHARTER-1",
        "title": "Charter",
        "kind": "passenger",
        "departure_airport": "LSZB",
        "arrival_airport": "LSZA",
        "reward_minor_units": 135000,
        "currency": "CHF",
        "passenger_count": 4,
    }
    with pytest.raises(ValidationError):
        MissionCreate.model_validate(values | changes)


def test_operator_offers_and_authenticated_listing(client, monkeypatch, capsys):
    suffix = uuid.uuid4().hex[:10].upper()
    departure, arrival = "D" + suffix, "A" + suffix
    passenger_ref, cargo_ref = "P" + suffix, "C" + suffix
    url = os.environ["TEST_DATABASE_URL"]
    engine = create_engine(url)
    with Session(engine) as session:
        session.add_all(
            [
                Airport(
                    identifier=departure, name="Departure", latitude=1, longitude=2
                ),
                Airport(identifier=arrival, name="Arrival", latitude=3, longitude=4),
            ]
        )
        session.commit()
    monkeypatch.setattr(
        mission_command, "create_database_engine", lambda: create_engine(url)
    )

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["missions", *args])
        return mission_command.main()

    try:
        passenger = [
            passenger_ref.lower(),
            "Charter",
            "passenger",
            departure.lower(),
            arrival,
            "135000",
            "chf",
            "--passengers",
            "4",
        ]
        assert run(*passenger) == 0
        assert f"Created mission {passenger_ref}" in capsys.readouterr().out
        assert run(*passenger) == 1
        assert "already exists" in capsys.readouterr().err
        assert (
            run(
                cargo_ref,
                "Cargo",
                "cargo",
                departure,
                arrival,
                "220000",
                "CHF",
                "--cargo-kg",
                "220.25",
            )
            == 0
        )
        assert (
            run(
                "MISSING",
                "Charter",
                "passenger",
                departure,
                "UNKNOWN",
                "100",
                "CHF",
                "--passengers",
                "1",
            )
            == 1
        )
        assert "not found" in capsys.readouterr().err
        assert (
            run(
                "INVALID",
                "Charter",
                "passenger",
                departure,
                arrival,
                "100",
                "CHF",
                "--cargo-kg",
                "1",
            )
            == 2
        )
        assert "Invalid mission" in capsys.readouterr().err

        assert client.get("/missions").status_code == 401
        assert (
            client.post(
                "/auth/register",
                json={"username": "pilot", "password": "a-long-test-password"},
            ).status_code
            == 201
        )
        token = client.post(
            "/auth/login",
            json={"username": "pilot", "password": "a-long-test-password"},
        ).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        assert client.post("/missions", headers=headers, json={}).status_code == 405
        offers = client.get("/missions", headers=headers)
        assert offers.status_code == 200
        by_ref = {offer["reference"]: offer for offer in offers.json()}
        assert by_ref[passenger_ref]["reward_minor_units"] == 135000
        assert by_ref[passenger_ref]["currency"] == "CHF"
        assert by_ref[passenger_ref]["passenger_count"] == 4
        assert by_ref[cargo_ref]["cargo_kg"] == "220.25"
        assert by_ref[cargo_ref]["passenger_count"] is None
    finally:
        try:
            with Session(engine) as session:
                session.execute(
                    delete(Mission).where(
                        Mission.reference.in_([passenger_ref, cargo_ref])
                    )
                )
                session.execute(
                    delete(Airport).where(Airport.identifier.in_([departure, arrival]))
                )
                session.commit()
        finally:
            engine.dispose()
