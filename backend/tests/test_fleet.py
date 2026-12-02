import os
import sys
import uuid

from sqlalchemy import create_engine, delete
from sqlalchemy.orm import Session

from app import airports as airport_command
from app.database import get_session
from app.models import Airport


def create_account(client, username):
    password = "a-long-test-password"
    response = client.post(
        "/auth/register", json={"username": username, "password": password}
    )
    assert response.status_code == 201
    token = client.post(
        "/auth/login", json={"username": username, "password": password}
    ).json()["access_token"]
    return response.json()["id"], {"Authorization": f"Bearer {token}"}


def add_airport(client):
    generator = client.app.dependency_overrides[get_session]()
    try:
        session = next(generator)
        session.add(
            Airport(identifier="LSZB", name="Bern", latitude=46.91, longitude=7.50)
        )
        session.commit()
    finally:
        generator.close()


def test_fleet_visibility_and_company_permissions(client):
    alice_id, alice = create_account(client, "alice")
    _, bob = create_account(client, "bob")
    _, charlie = create_account(client, "charlie")
    add_airport(client)
    company = client.post("/companies", headers=alice, json={"name": "Alpine"}).json()
    member_url = f"/companies/{company['id']}/members"
    assert (
        client.post(member_url, headers=alice, json={"username": "bob"}).status_code
        == 201
    )
    details = {
        "registration": " hb-ton ",
        "aircraft_type": "C172",
        "airport_identifier": "lszb",
    }

    personal = client.post("/aircraft", headers=alice, json=details)
    assert personal.status_code == 201
    assert personal.json()["registration"] == "HB-TON"
    assert personal.json()["owner_user_id"] == alice_id
    assert personal.json()["company_id"] is None
    assert personal.json()["status"] == "available"
    assert client.post("/aircraft", headers=alice, json=details).status_code == 409

    shared = details | {"registration": "HB-ALP", "company_id": company["id"]}
    assert client.post("/aircraft", headers=bob, json=shared).status_code == 403
    assert client.post("/aircraft", headers=charlie, json=shared).status_code == 404
    created = client.post("/aircraft", headers=alice, json=shared)
    assert created.status_code == 201
    assert created.json()["company_id"] == company["id"]
    assert created.json()["owner_user_id"] is None

    assert [
        a["registration"] for a in client.get("/aircraft", headers=alice).json()
    ] == [
        "HB-ALP",
        "HB-TON",
    ]
    assert client.get("/aircraft", headers=bob).json() == [created.json()]
    assert client.get("/aircraft", headers=charlie).json() == []
    assert client.get("/aircraft").status_code == 401


def test_airport_catalog_and_aircraft_input_validation(client):
    _, alice = create_account(client, "alice")
    add_airport(client)
    assert client.get("/airports").status_code == 401
    airports = client.get("/airports", headers=alice)
    assert airports.status_code == 200
    assert airports.json()[0]["identifier"] == "LSZB"
    details = {
        "registration": "N123AB",
        "aircraft_type": "C172",
        "airport_identifier": "UNKNOWN",
    }
    assert client.post("/aircraft", headers=alice, json=details).status_code == 404
    assert (
        client.post(
            "/aircraft", headers=alice, json=details | {"registration": "bad value"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/aircraft",
            headers=alice,
            json=details | {"airport_identifier": "LSZB", "status": "in_flight"},
        ).status_code
        == 422
    )


def test_airport_operator_command(client, monkeypatch, capsys):
    identifier = "T" + uuid.uuid4().hex[:12].upper()
    url = os.environ["TEST_DATABASE_URL"]
    monkeypatch.setattr(
        airport_command, "create_database_engine", lambda: create_engine(url)
    )
    monkeypatch.setattr(
        sys, "argv", ["airports", identifier.lower(), "Test Airport", "45", "7"]
    )
    inserted = False
    try:
        assert airport_command.main() == 0
        inserted = True
        assert f"Added airport {identifier}" in capsys.readouterr().out
        assert airport_command.main() == 1
        assert "already exists" in capsys.readouterr().err
        monkeypatch.setattr(sys, "argv", ["airports", "BAD", "Invalid", "91", "7"])
        assert airport_command.main() == 2
        assert "Invalid airport" in capsys.readouterr().err
    finally:
        if inserted:
            engine = create_engine(url)
            try:
                with Session(engine) as session:
                    session.execute(
                        delete(Airport).where(Airport.identifier == identifier)
                    )
                    session.commit()
            finally:
                engine.dispose()
