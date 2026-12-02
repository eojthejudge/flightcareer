"""Operator command for creating mission offers."""

import argparse
import sys

from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import create_database_engine, is_unique_violation
from app.models import Airport, Mission
from app.schemas import MissionCreate


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a mission offer")
    parser.add_argument("reference")
    parser.add_argument("title")
    parser.add_argument("kind", choices=("passenger", "cargo"))
    parser.add_argument("departure_airport")
    parser.add_argument("arrival_airport")
    parser.add_argument("reward_minor_units", type=int)
    parser.add_argument("currency")
    payload = parser.add_mutually_exclusive_group(required=True)
    payload.add_argument("--passengers", type=int, dest="passenger_count")
    payload.add_argument("--cargo-kg", dest="cargo_kg")
    args = parser.parse_args()
    try:
        offer = MissionCreate(**vars(args))
    except ValidationError as exc:
        print(f"Invalid mission: {exc}", file=sys.stderr)
        return 2

    engine = create_database_engine()
    try:
        with Session(engine) as session:
            for identifier in (offer.departure_airport, offer.arrival_airport):
                if session.get(Airport, identifier) is None:
                    print(f"Airport {identifier} not found", file=sys.stderr)
                    return 1
            session.add(Mission(**offer.model_dump()))
            try:
                session.commit()
            except IntegrityError as exc:
                session.rollback()
                if not is_unique_violation(exc, "missions_reference_key"):
                    raise
                print(f"Mission {offer.reference} already exists", file=sys.stderr)
                return 1
        print(f"Created mission {offer.reference}")
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
