"""Operator command for adding airports before the bulk import is implemented."""

import argparse
import sys

from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import create_database_engine
from app.models import Airport
from app.schemas import AirportCreate


def main() -> int:
    parser = argparse.ArgumentParser(description="Add an airport to the local catalog")
    parser.add_argument("identifier")
    parser.add_argument("name")
    parser.add_argument("latitude", type=float)
    parser.add_argument("longitude", type=float)
    args = parser.parse_args()
    try:
        airport = AirportCreate(
            identifier=args.identifier,
            name=args.name,
            latitude=args.latitude,
            longitude=args.longitude,
        )
    except ValidationError as exc:
        print(f"Invalid airport: {exc}", file=sys.stderr)
        return 2

    engine = create_database_engine()
    try:
        with Session(engine) as session:
            session.add(Airport(**airport.model_dump()))
            try:
                session.commit()
            except IntegrityError as exc:
                session.rollback()
                if (
                    getattr(exc.orig, "sqlstate", None) != "23505"
                    or getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
                    != "airports_pkey"
                ):
                    raise
                print(f"Airport {airport.identifier} already exists", file=sys.stderr)
                return 1
        print(f"Added airport {airport.identifier}")
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
