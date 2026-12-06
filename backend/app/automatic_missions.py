"""Periodically replenish randomly selected passenger and cargo offers."""

import logging
import os
import random
import time
import uuid
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import create_database_engine
from app.mission_generator import aircraft_suitable
from app.models import Aircraft, Airport, Mission, MissionAssignment
from app.schemas import Currency
from app.telemetry import distance_nm
from pydantic import TypeAdapter

logger = logging.getLogger(__name__)
LOCK_ID = 5548423615032732739


@dataclass(frozen=True)
class Settings:
    per_kind: int = 3
    interval_minutes: int = 60
    currency: str = "CHF"
    base_reward: int = 10000
    reward_per_nm: int = 500

    def __post_init__(self):
        if not 1 <= self.per_kind <= 100:
            raise ValueError("Offers per airport and kind must be between 1 and 100")
        if not 1 <= self.interval_minutes <= 10080:
            raise ValueError("Interval must be between 1 and 10080 minutes")
        if not 1 <= self.base_reward <= 1_000_000_000:
            raise ValueError("Base reward must be between 1 and 1000000000")
        if not 0 <= self.reward_per_nm <= 1_000_000:
            raise ValueError("Reward per NM must be between 0 and 1000000")
        if TypeAdapter(Currency).validate_python(self.currency) != self.currency:
            raise ValueError("Currency must be an uppercase three-letter code")

    @classmethod
    def from_environment(cls):
        return cls(
            per_kind=int(os.getenv("MISSION_OFFERS_PER_KIND", "3")),
            interval_minutes=int(os.getenv("MISSION_INTERVAL_MINUTES", "60")),
            currency=os.getenv("MISSION_CURRENCY", "CHF"),
            base_reward=int(os.getenv("MISSION_BASE_REWARD", "10000")),
            reward_per_nm=int(os.getenv("MISSION_REWARD_PER_NM", "500")),
        )


def replenish(session: Session, settings: Settings, rng: random.Random) -> int | None:
    if not session.scalar(
        text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": LOCK_ID}
    ):
        session.rollback()
        return None

    airports = list(
        session.scalars(select(Airport).where(Airport.longest_runway_ft.is_not(None)))
    )
    aircraft = list(
        session.scalars(
            select(Aircraft).where(
                Aircraft.passenger_capacity.is_not(None),
                Aircraft.minimum_runway_ft.is_not(None),
                Aircraft.range_nm.is_not(None),
                Aircraft.cargo_capacity_kg.is_not(None),
            )
        )
    )
    if not aircraft:
        logger.warning(
            "No aircraft have complete performance profiles; no offers can be generated"
        )
    if len(airports) < 2:
        logger.warning("Fewer than two airports have known runway lengths")
    existing = session.execute(
        select(Mission.departure_airport, Mission.arrival_airport, Mission.kind).where(
            ~select(MissionAssignment.id)
            .where(MissionAssignment.mission_id == Mission.id)
            .exists()
        )
    ).all()
    counts: dict[tuple[str, str], int] = {}
    destinations: dict[tuple[str, str], set[str]] = {}
    for departure, arrival, kind in existing:
        key = (departure, kind)
        counts[key] = counts.get(key, 0) + 1
        destinations.setdefault(key, set()).add(arrival)

    created = 0
    rng.shuffle(airports)
    for departure in airports:
        for kind in ("passenger", "cargo"):
            key = (departure.identifier, kind)
            needed = max(0, settings.per_kind - counts.get(key, 0))
            if not needed:
                continue
            options = [
                airport
                for airport in airports
                if airport.identifier != departure.identifier
            ]
            rng.shuffle(options)
            for arrival in options:
                if arrival.identifier in destinations.get(key, set()):
                    continue
                distance = distance_nm(
                    departure.latitude,
                    departure.longitude,
                    arrival.latitude,
                    arrival.longitude,
                )
                reward = settings.base_reward + int(
                    (Decimal(str(distance)) * settings.reward_per_nm).quantize(
                        Decimal("1"), rounding=ROUND_HALF_UP
                    )
                )
                eligible = []
                for plane in aircraft:
                    capacity = (
                        plane.passenger_capacity
                        if kind == "passenger"
                        else plane.cargo_capacity_kg
                    )
                    if not capacity or (kind == "cargo" and capacity < Decimal("0.01")):
                        continue
                    probe = Mission(
                        departure_airport=departure.identifier,
                        arrival_airport=arrival.identifier,
                        kind=kind,
                        passenger_count=1 if kind == "passenger" else None,
                        cargo_kg=Decimal("0.01") if kind == "cargo" else None,
                    )
                    if aircraft_suitable(session, plane, probe):
                        eligible.append(plane)
                if not eligible:
                    continue
                plane = rng.choice(eligible)
                passengers = (
                    rng.randint(1, plane.passenger_capacity)
                    if kind == "passenger"
                    else None
                )
                cargo = (
                    Decimal(rng.randint(1, int(plane.cargo_capacity_kg * 100))) / 100
                    if kind == "cargo"
                    else None
                )
                session.add(
                    Mission(
                        reference="AUTO-" + uuid.uuid4().hex.upper(),
                        title=f"{departure.identifier} to {arrival.identifier}",
                        kind=kind,
                        departure_airport=departure.identifier,
                        arrival_airport=arrival.identifier,
                        passenger_count=passengers,
                        cargo_kg=cargo,
                        currency=settings.currency,
                        reward_minor_units=reward,
                        generated=True,
                    )
                )
                destinations.setdefault(key, set()).add(arrival.identifier)
                created += 1
                needed -= 1
                if not needed:
                    break
    session.commit()
    logger.info("Automatic generation created %d offers", created)
    return created


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    settings = Settings.from_environment()
    engine = create_database_engine()
    rng = random.Random()
    try:
        while True:
            try:
                with Session(engine) as session:
                    if replenish(session, settings, rng) is None:
                        logger.info("Another generator is running; skipping this pass")
            except SQLAlchemyError:
                logger.exception(
                    "Automatic mission generation failed; retrying next interval"
                )
            time.sleep(settings.interval_minutes * 60)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
