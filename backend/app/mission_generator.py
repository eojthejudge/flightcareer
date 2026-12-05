"""Generate deterministic offers using a configured aircraft profile."""

import argparse
import hashlib
import json
import sys
from decimal import Decimal, ROUND_HALF_UP

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.database import create_database_engine
from app.models import Aircraft, Airport, Mission
from app.schemas import MissionCreate
from app.telemetry import distance_nm


def aircraft_suitable(session: Session, aircraft: Aircraft, mission: Mission) -> bool:
    if any(
        value is None
        for value in (
            aircraft.passenger_capacity,
            aircraft.cargo_capacity_kg,
            aircraft.minimum_runway_ft,
            aircraft.range_nm,
        )
    ):
        return False
    departure = session.get(Airport, mission.departure_airport)
    arrival = session.get(Airport, mission.arrival_airport)
    if departure is None or arrival is None:
        return False
    if any(
        airport.longest_runway_ft is None
        or airport.longest_runway_ft < aircraft.minimum_runway_ft
        for airport in (departure, arrival)
    ):
        return False
    if (
        distance_nm(
            departure.latitude, departure.longitude, arrival.latitude, arrival.longitude
        )
        > aircraft.range_nm
    ):
        return False
    if mission.kind == "passenger":
        return mission.passenger_count <= aircraft.passenger_capacity
    return mission.cargo_kg <= aircraft.cargo_capacity_kg


def generate_offers(
    session: Session,
    aircraft: Aircraft,
    kind: str,
    passenger_count: int | None,
    cargo_kg: str | None,
    currency: str,
    base_reward: int,
    reward_per_nm: int,
    limit: int,
) -> tuple[int, int]:
    if base_reward < 0 or reward_per_nm < 0 or base_reward + reward_per_nm == 0:
        raise ValueError("Reward rates must be non-negative and not both zero")
    if limit < 1:
        raise ValueError("Limit must be positive")
    departure = session.get(Airport, aircraft.airport_identifier)
    if departure is None:
        raise ValueError("Aircraft departure airport not found")
    if aircraft.passenger_capacity is None:
        raise ValueError("Aircraft needs a performance profile")
    # Validate the common offer fields before checking candidate airports.
    template = MissionCreate(
        reference="GEN-VALIDATE",
        title="Generated",
        kind=kind,
        departure_airport=departure.identifier,
        arrival_airport="VALIDATE",
        reward_minor_units=max(1, base_reward),
        currency=currency,
        passenger_count=passenger_count,
        cargo_kg=cargo_kg,
    )
    created = skipped = candidates = 0
    for arrival in session.scalars(select(Airport).order_by(Airport.identifier)):
        if arrival.identifier == departure.identifier:
            continue
        distance = distance_nm(
            departure.latitude, departure.longitude, arrival.latitude, arrival.longitude
        )
        reward = base_reward + int(
            (Decimal(str(distance)) * reward_per_nm).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        )
        identity = json.dumps(
            [
                departure.identifier,
                arrival.identifier,
                kind,
                passenger_count,
                str(template.cargo_kg.quantize(Decimal("0.01")))
                if template.cargo_kg is not None
                else None,
                template.currency,
                base_reward,
                reward_per_nm,
            ],
            separators=(",", ":"),
        )
        reference = (
            "GEN-" + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:32].upper()
        )
        offer = MissionCreate(
            reference=reference,
            title=f"{departure.identifier} to {arrival.identifier}",
            kind=kind,
            departure_airport=departure.identifier,
            arrival_airport=arrival.identifier,
            reward_minor_units=reward,
            currency=template.currency,
            passenger_count=passenger_count,
            cargo_kg=template.cargo_kg,
        )
        mission = Mission(**offer.model_dump(), generated=True)
        if not aircraft_suitable(session, aircraft, mission):
            continue
        candidates += 1
        stmt = insert(Mission).values(**offer.model_dump(), generated=True)
        inserted_id = session.scalar(
            stmt.on_conflict_do_nothing(index_elements=[Mission.reference]).returning(
                Mission.id
            )
        )
        if inserted_id is not None:
            created += 1
        else:
            skipped += 1
        if candidates >= limit:
            break
    session.commit()
    return created, skipped


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("registration")
    parser.add_argument("kind", choices=("passenger", "cargo"))
    payload = parser.add_mutually_exclusive_group(required=True)
    payload.add_argument("--passengers", type=int)
    payload.add_argument("--cargo-kg")
    parser.add_argument("--currency", required=True)
    parser.add_argument("--base-reward", required=True, type=int)
    parser.add_argument("--reward-per-nm", required=True, type=int)
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()
    engine = create_database_engine()
    try:
        with Session(engine) as session:
            aircraft = session.scalar(
                select(Aircraft).where(
                    Aircraft.registration == args.registration.strip().upper()
                )
            )
            if aircraft is None:
                print("Aircraft not found", file=sys.stderr)
                return 1
            try:
                created, skipped = generate_offers(
                    session,
                    aircraft,
                    args.kind,
                    args.passengers,
                    args.cargo_kg,
                    args.currency,
                    args.base_reward,
                    args.reward_per_nm,
                    args.limit,
                )
            except (ValueError, ValidationError) as exc:
                print(f"Invalid generation request: {exc}", file=sys.stderr)
                return 2
            print(f"Generated {created} offers; {skipped} already existed.")
            return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
