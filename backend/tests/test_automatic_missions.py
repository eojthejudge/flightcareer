import os
import random
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.automatic_missions import LOCK_ID, Settings, replenish
from app.database import get_session
from app.models import Aircraft, Airport, Mission, MissionAssignment, Pilot, User


def test_automatic_replenishes_and_respects_profiles_and_inventory(client):
    generator = client.app.dependency_overrides[get_session]()
    try:
        session = next(generator)
        user = User(username="automatic", password_hash="hash")
        session.add(user)
        session.flush()
        pilot = Pilot(user_id=user.id, name="Pilot")
        session.add(pilot)
        session.add_all(
            [
                Airport(
                    identifier="LSZA",
                    name="A",
                    latitude=46,
                    longitude=8,
                    longest_runway_ft=4000,
                ),
                Airport(
                    identifier="LSZB",
                    name="B",
                    latitude=46,
                    longitude=7,
                    longest_runway_ft=4000,
                ),
                Airport(
                    identifier="LSZL",
                    name="C",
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
        session.flush()
        aircraft = Aircraft(
            registration="HB-AUTO",
            aircraft_type="C172",
            airport_identifier="LSZA",
            owner_user_id=user.id,
            passenger_station_indexes=[],
            cargo_station_indexes=[],
            passenger_capacity=2,
            cargo_capacity_kg=Decimal("100"),
            minimum_runway_ft=2000,
            range_nm=100,
        )
        session.add(aircraft)
        session.commit()
        settings = Settings(per_kind=3)
        assert replenish(session, settings, random.Random(1)) == 4
        offers = list(session.scalars(select(Mission)))
        assert {(m.departure_airport, m.arrival_airport, m.kind) for m in offers} == {
            ("LSZA", "LSZB", "cargo"),
            ("LSZA", "LSZB", "passenger"),
            ("LSZB", "LSZA", "cargo"),
            ("LSZB", "LSZA", "passenger"),
        }
        assert all(
            m.generated and m.currency == "CHF" and m.reward_minor_units == 30854
            for m in offers
        )
        assert all(1 <= m.passenger_count <= 2 for m in offers if m.kind == "passenger")
        assert all(
            Decimal("0.01") <= m.cargo_kg <= Decimal("100")
            for m in offers
            if m.kind == "cargo"
        )
        assert replenish(session, settings, random.Random(2)) == 0
        session.add(
            MissionAssignment(
                mission_id=offers[0].id, pilot_id=pilot.id, aircraft_id=aircraft.id
            )
        )
        session.commit()
        assert replenish(session, settings, random.Random(3)) == 1
        assert len(list(session.scalars(select(Mission)))) == 5
    finally:
        generator.close()


def test_no_profile_and_invalid_settings(client):
    generator = client.app.dependency_overrides[get_session]()
    try:
        session = next(generator)
        session.add_all(
            [
                Airport(
                    identifier="LSZA",
                    name="A",
                    latitude=46,
                    longitude=8,
                    longest_runway_ft=4000,
                ),
                Airport(
                    identifier="LSZB",
                    name="B",
                    latitude=46,
                    longitude=7,
                    longest_runway_ft=4000,
                ),
            ]
        )
        session.commit()
        assert replenish(session, Settings(), random.Random(1)) == 0
        assert not list(session.scalars(select(Mission)))
        with pytest.raises(ValueError):
            Settings(per_kind=0)
        with pytest.raises(ValueError):
            Settings(interval_minutes=0)
    finally:
        generator.close()


def test_available_manual_offers_count_toward_limit(client):
    generator = client.app.dependency_overrides[get_session]()
    try:
        session = next(generator)
        user = User(username="pilot2", password_hash="hash")
        session.add(user)
        session.flush()
        session.add_all(
            Airport(
                identifier=f"LS{code}",
                name=code,
                latitude=46,
                longitude=longitude,
                longest_runway_ft=4000,
            )
            for code, longitude in [("AA", 7), ("AB", 7.1), ("AC", 7.2), ("AD", 7.3)]
        )
        session.flush()
        session.add(
            Aircraft(
                registration="HB-PLANE",
                aircraft_type="C172",
                airport_identifier="LSAA",
                owner_user_id=user.id,
                passenger_station_indexes=[],
                cargo_station_indexes=[],
                passenger_capacity=2,
                cargo_capacity_kg=Decimal("10"),
                minimum_runway_ft=2000,
                range_nm=100,
            )
        )
        session.add(
            Mission(
                reference="MANUAL",
                title="Manual",
                kind="cargo",
                departure_airport="LSAA",
                arrival_airport="LSAB",
                reward_minor_units=100,
                currency="CHF",
                cargo_kg=Decimal("5"),
            )
        )
        session.commit()
        settings = Settings(per_kind=2)
        replenish(session, settings, random.Random(5))
        offers = list(
            session.scalars(select(Mission).where(Mission.departure_airport == "LSAA"))
        )
        assert sum(m.kind == "cargo" for m in offers) == 2
        assert sum(m.kind == "passenger" for m in offers) == 2
        assert len({(m.arrival_airport, m.kind) for m in offers}) == len(offers)
        assert replenish(session, settings, random.Random(9)) == 0
    finally:
        generator.close()


def test_concurrent_worker_skips_locked_pass(client):
    engine = create_engine(os.environ["TEST_DATABASE_URL"])
    try:
        with Session(engine) as first, Session(engine) as second:
            first.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": LOCK_ID})
            assert replenish(second, Settings(), random.Random(1)) is None
            first.rollback()
    finally:
        engine.dispose()
