from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.database import database_url
from app.main import app


def test_app_rejects_missing_or_short_signing_key(monkeypatch):
    monkeypatch.setenv("AUTH_SECRET_KEY", "short")
    with pytest.raises(RuntimeError, match="AUTH_SECRET_KEY"):
        with TestClient(app):
            pass


def test_health_checks_database_and_exposes_openapi(monkeypatch):
    monkeypatch.setenv("AUTH_SECRET_KEY", "a" * 32)
    engine = MagicMock()
    with patch("app.main.create_database_engine", return_value=engine):
        with TestClient(app) as client:
            response = client.get("/health")
            openapi = client.get("/openapi.json")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert "/health" in openapi.json()["paths"]
    engine.connect.return_value.__enter__.return_value.execute.assert_called_once()
    engine.dispose.assert_called_once()


def test_health_returns_unavailable_when_database_fails(monkeypatch):
    monkeypatch.setenv("AUTH_SECRET_KEY", "a" * 32)
    engine = MagicMock()
    engine.connect.side_effect = OperationalError("SELECT 1", {}, Exception("offline"))
    with patch("app.main.create_database_engine", return_value=engine):
        with TestClient(app) as client:
            response = client.get("/health")

    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}


def test_database_url_preserves_special_characters(monkeypatch):
    monkeypatch.setenv("POSTGRES_USER", "flight@career")
    monkeypatch.setenv("POSTGRES_PASSWORD", "p@ss:/word")
    monkeypatch.setenv("POSTGRES_DB", "flightcareer")

    url = database_url()

    assert url.username == "flight@career"
    assert url.password == "p@ss:/word"
    assert "p%40ss%3A%2Fword" in url.render_as_string(hide_password=False)
