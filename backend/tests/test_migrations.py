import os
import uuid
from pathlib import Path
from unittest.mock import patch

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text


def test_upgrade_preserves_existing_data():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a dedicated PostgreSQL test database")
    admin = create_engine(url)
    schema = "migration_test_" + uuid.uuid4().hex
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))

    engine = create_engine(url, connect_args={"options": f"-csearch_path={schema}"})
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    try:
        with patch("app.database.create_database_engine", return_value=engine):
            command.upgrade(config, "20261202_0001")
            with engine.begin() as connection:
                connection.execute(text("CREATE TABLE existing_data (value text)"))
                connection.execute(
                    text("INSERT INTO existing_data VALUES ('preserved')")
                )
            command.upgrade(config, "20261202_0002")
            user_id = uuid.uuid4()
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "INSERT INTO users (id, username, password_hash) "
                        "VALUES (:id, :username, :password_hash)"
                    ),
                    {"id": user_id, "username": "existing", "password_hash": "hash"},
                )
            command.upgrade(config, "20261202_0003")
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "INSERT INTO airports (identifier, name, latitude, longitude) "
                        "VALUES ('LSZB', 'Bern', 46.9, 7.5)"
                    )
                )
            command.upgrade(config, "20261202_0004")
            mission_id = uuid.uuid4()
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "INSERT INTO airports (identifier, name, latitude, longitude) "
                        "VALUES ('LSZA', 'Lugano', 46, 8)"
                    )
                )
                connection.execute(
                    text(
                        "INSERT INTO missions (id, reference, title, kind, "
                        "departure_airport, arrival_airport, reward_minor_units, "
                        "currency, passenger_count) VALUES (:id, 'EXISTING', 'Trip', "
                        "'passenger', 'LSZB', 'LSZA', 100, 'CHF', 1)"
                    ),
                    {"id": mission_id},
                )
            command.upgrade(config, "20261202_0005")
            pilot_id, aircraft_id, assignment_id = (
                uuid.uuid4(),
                uuid.uuid4(),
                uuid.uuid4(),
            )
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "INSERT INTO pilots (id, user_id, name) VALUES (:id, :user, 'Pilot')"
                    ),
                    {"id": pilot_id, "user": user_id},
                )
                connection.execute(
                    text(
                        "INSERT INTO aircraft (id, registration, aircraft_type, airport_identifier, "
                        "owner_user_id, status) VALUES (:id, 'HB-OLD', 'C172', 'LSZB', :user, 'reserved')"
                    ),
                    {"id": aircraft_id, "user": user_id},
                )
                connection.execute(
                    text(
                        "INSERT INTO mission_assignments (id, mission_id, pilot_id, aircraft_id) "
                        "VALUES (:id, :mission, :pilot, :aircraft)"
                    ),
                    {
                        "id": assignment_id,
                        "mission": mission_id,
                        "pilot": pilot_id,
                        "aircraft": aircraft_id,
                    },
                )
            command.upgrade(config, "20261202_0006")
            flight_id = uuid.uuid4()
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "INSERT INTO flight_sessions (id, assignment_id, status) "
                        "VALUES (:id, :assignment, 'created')"
                    ),
                    {"id": flight_id, "assignment": assignment_id},
                )
            command.upgrade(config, "20261202_0007")
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "INSERT INTO telemetry_summaries "
                        "(flight_session_id, sample_count, first_sample, latest_sample, gap_count, jump_count) "
                        "VALUES (:id, 1, '{\"on_ground\": true}', '{\"on_ground\": true}', 0, 0)"
                    ),
                    {"id": flight_id},
                )
            command.upgrade(config, "20261202_0008")
            company_id = uuid.uuid4()
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "INSERT INTO companies (id, name) VALUES (:id, 'Existing company')"
                    ),
                    {"id": company_id},
                )
                connection.execute(
                    text("UPDATE missions SET reward_minor_units = 101 WHERE id = :id"),
                    {"id": mission_id},
                )
                connection.execute(
                    text(
                        "UPDATE flight_sessions SET status = 'submitted' WHERE id = :id"
                    ),
                    {"id": flight_id},
                )
                connection.execute(
                    text(
                        "UPDATE aircraft SET status = 'in_flight', owner_user_id = NULL, company_id = :company WHERE id = :id"
                    ),
                    {"id": aircraft_id, "company": company_id},
                )
                connection.execute(
                    text(
                        "INSERT INTO flight_submissions "
                        "(flight_session_id, departure_distance_nm, arrival_distance_nm, review_reasons) "
                        "VALUES (:id, 0, 0, '[]')"
                    ),
                    {"id": flight_id},
                )
            command.upgrade(config, "head")
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "INSERT INTO flight_reviews "
                        "(flight_session_id, decision, reviewed_by, reason) "
                        "VALUES (:id, 'rejected', 'Existing operator', 'Existing decision')"
                    ),
                    {"id": flight_id},
                )
        with engine.connect() as connection:
            assert (
                connection.scalar(text("SELECT value FROM existing_data"))
                == "preserved"
            )
            assert (
                connection.scalar(
                    text("SELECT username FROM users WHERE id = :id"), {"id": user_id}
                )
                == "existing"
            )
            assert (
                connection.scalar(
                    text("SELECT name FROM airports WHERE identifier = 'LSZB'")
                )
                == "Bern"
            )
            assert (
                connection.scalar(
                    text("SELECT reference FROM missions WHERE id = :id"),
                    {"id": mission_id},
                )
                == "EXISTING"
            )
            assert (
                connection.scalar(
                    text("SELECT aircraft_id FROM mission_assignments WHERE id = :id"),
                    {"id": assignment_id},
                )
                == aircraft_id
            )
            assert (
                connection.scalar(
                    text("SELECT status FROM flight_sessions WHERE id = :id"),
                    {"id": flight_id},
                )
                == "submitted"
            )
            reasons = connection.scalar(
                text(
                    "SELECT review_reasons FROM flight_submissions WHERE flight_session_id = :id"
                ),
                {"id": flight_id},
            )
            assert reasons == ["speed_history_incomplete"]
            assert (
                connection.scalar(
                    text(
                        "SELECT count(*) FROM ledger_entries WHERE flight_session_id = :id"
                    ),
                    {"id": flight_id},
                )
                == 0
            )
            assert (
                connection.scalar(
                    text("SELECT airport_identifier FROM aircraft WHERE id = :id"),
                    {"id": aircraft_id},
                )
                == "LSZB"
            )
            with engine.connect() as verify:
                row = verify.execute(
                    text(
                        "SELECT sample_count, airborne_seen FROM telemetry_summaries WHERE flight_session_id = :id"
                    ),
                    {"id": flight_id},
                ).one()
                assert row.sample_count == 1
                assert row.airborne_seen is None
            assert (
                connection.scalar(text("SELECT version_num FROM alembic_version"))
                == ScriptDirectory.from_config(config).get_current_head()
            )
            review = connection.execute(
                text(
                    "SELECT decision, reviewed_by, reason FROM flight_reviews "
                    "WHERE flight_session_id = :id"
                ),
                {"id": flight_id},
            ).one()
            assert tuple(review) == (
                "rejected",
                "Existing operator",
                "Existing decision",
            )
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()
