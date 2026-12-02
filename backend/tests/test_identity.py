import os
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database import get_session
from app.main import app
from app.models import User

TEST_KEY = "test-signing-key-not-for-production-12345"
PASSWORD = "a-long-test-password"


@pytest.fixture
def client(monkeypatch):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a migrated PostgreSQL test database")
    engine = create_engine(url)
    connection = engine.connect()
    transaction = connection.begin()
    monkeypatch.setenv("AUTH_SECRET_KEY", TEST_KEY)

    def test_session():
        with Session(
            bind=connection, join_transaction_mode="create_savepoint"
        ) as session:
            yield session

    app.dependency_overrides[get_session] = test_session
    try:
        with patch("app.main.create_database_engine", return_value=engine):
            with TestClient(app) as test_client:
                yield test_client
    finally:
        app.dependency_overrides.clear()
        transaction.rollback()
        connection.close()
        engine.dispose()


def register(client, username):
    return client.post(
        "/auth/register", json={"username": username, "password": PASSWORD}
    )


def login(client, username):
    response = client.post(
        "/auth/login", json={"username": username, "password": PASSWORD}
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_registration_login_and_token_validation(client):
    created = register(client, " Alice ")
    assert created.status_code == 201
    assert created.json()["username"] == "alice"
    assert set(created.json()) == {"id", "username"}
    assert register(client, "alice").status_code == 409
    assert register(client, "not valid").status_code == 422
    assert (
        client.post(
            "/auth/login", json={"username": "alice", "password": "wrong"}
        ).status_code
        == 401
    )
    assert client.get("/auth/me").status_code == 401
    headers = login(client, "alice")
    assert client.get("/auth/me", headers=headers).json() == created.json()

    session_generator = client.app.dependency_overrides[get_session]()
    try:
        session = next(session_generator)
        stored_user = session.scalar(select(User).where(User.username == "alice"))
        assert stored_user.password_hash.startswith("$argon2id$")
        assert stored_user.password_hash != PASSWORD
    finally:
        session_generator.close()

    expired = jwt.encode(
        {
            "sub": created.json()["id"],
            "iat": datetime.now(timezone.utc) - timedelta(hours=1),
            "exp": datetime.now(timezone.utc) - timedelta(minutes=1),
        },
        TEST_KEY,
        algorithm="HS256",
    )
    assert (
        client.get(
            "/auth/me", headers={"Authorization": f"Bearer {expired}"}
        ).status_code
        == 401
    )
    assert (
        client.get(
            "/auth/me", headers={"Authorization": "Bearer not-a-token"}
        ).status_code
        == 401
    )


def test_pilots_are_private_and_unique(client):
    assert register(client, "alice").status_code == 201
    assert register(client, "bob").status_code == 201
    alice = login(client, "alice")
    bob = login(client, "bob")
    created = client.post("/pilots", headers=alice, json={"name": "Alice"})
    assert created.status_code == 201
    assert (
        client.post("/pilots", headers=alice, json={"name": "Other"}).status_code == 409
    )
    assert client.get("/pilots", headers=alice).json() == [created.json()]
    assert client.get("/pilots", headers=bob).json() == []


def test_company_membership_and_role_boundaries(client):
    for username in ("alice", "bob", "charlie"):
        assert register(client, username).status_code == 201
    alice, bob, charlie = (login(client, name) for name in ("alice", "bob", "charlie"))
    company = client.post("/companies", headers=alice, json={"name": "Alpine"})
    assert company.status_code == 201
    assert company.json()["role"] == "owner"
    company_id = company.json()["id"]
    path = f"/companies/{company_id}/members"
    assert client.get("/companies", headers=bob).json() == []
    assert client.get(path, headers=bob).status_code == 404
    assert client.post(path, headers=bob, json={"username": "bob"}).status_code == 404
    added = client.post(path, headers=alice, json={"username": "bob"})
    assert added.status_code == 201
    assert added.json()["role"] == "member"
    assert client.post(path, headers=alice, json={"username": "bob"}).status_code == 409
    assert (
        client.post(path, headers=bob, json={"username": "charlie"}).status_code == 403
    )
    assert client.get("/companies", headers=bob).json()[0]["role"] == "member"
    assert len(client.get(path, headers=bob).json()) == 2
    assert client.get(path, headers=charlie).status_code == 404
