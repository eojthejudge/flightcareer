"""Import a local OurAirports airport and runway CSV snapshot."""

import argparse
import csv
import sys
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.database import create_database_engine
from app.models import Airport
from app.schemas import AirportCreate

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "ourairports"
AIRPORT_FIELDS = {"ident", "type", "name", "latitude_deg", "longitude_deg"}
RUNWAY_FIELDS = {"airport_ident", "length_ft", "closed"}
AIRPORT_TYPES = {"small_airport", "medium_airport", "large_airport"}


def read_rows(path: Path, fields: set[str]) -> list[tuple[int, dict[str, str]]]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames is None or not fields.issubset(reader.fieldnames):
            raise ValueError(f"{path}: missing required columns {sorted(fields)}")
        return [(line, row) for line, row in enumerate(reader, 2)]


def import_airports(session: Session, airports_path: Path, runways_path: Path) -> int:
    airports = read_rows(airports_path, AIRPORT_FIELDS)
    runways = read_rows(runways_path, RUNWAY_FIELDS)
    lengths: dict[str, int] = {}
    errors = 0
    for line, row in runways:
        identifier = (row["airport_ident"] or "").strip().upper()
        if row["closed"] == "1":
            continue
        if row["closed"] != "0" or not identifier:
            print(
                f"{runways_path}:{line}: invalid runway identifier or closed flag",
                file=sys.stderr,
            )
            errors += 1
            continue
        if not row["length_ft"]:
            continue
        try:
            length = int(row["length_ft"])
            if length <= 0 or length > 2_147_483_647:
                raise ValueError("invalid runway length")
        except ValueError:
            print(f"{runways_path}:{line}: invalid runway length", file=sys.stderr)
            errors += 1
            continue
        lengths[identifier] = max(lengths.get(identifier, 0), length)

    seen: set[str] = set()
    count = 0
    for line, row in airports:
        if row["type"] not in AIRPORT_TYPES:
            continue
        try:
            airport = AirportCreate(
                identifier=row["ident"],
                name=row["name"],
                latitude=row["latitude_deg"],
                longitude=row["longitude_deg"],
            )
        except ValidationError as exc:
            print(f"{airports_path}:{line}: invalid airport: {exc}", file=sys.stderr)
            errors += 1
            continue
        if airport.identifier in seen:
            print(
                f"{airports_path}:{line}: duplicate identifier {airport.identifier}",
                file=sys.stderr,
            )
            errors += 1
            continue
        seen.add(airport.identifier)
        values = airport.model_dump() | {
            "longest_runway_ft": lengths.get(airport.identifier)
        }
        statement = insert(Airport).values(**values)
        session.execute(
            statement.on_conflict_do_update(
                index_elements=[Airport.identifier],
                set_={
                    key: getattr(statement.excluded, key)
                    for key in values
                    if key != "identifier"
                },
            )
        )
        count += 1
    session.commit()
    print(f"Imported {count} airports; {errors} invalid rows reported.")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--airports", type=Path, default=DATA_DIR / "airports.csv")
    parser.add_argument("--runways", type=Path, default=DATA_DIR / "runways.csv")
    args = parser.parse_args()
    engine = create_database_engine()
    try:
        with Session(engine) as session:
            try:
                errors = import_airports(session, args.airports, args.runways)
            except (OSError, ValueError, csv.Error) as exc:
                print(f"Airport import failed: {exc}", file=sys.stderr)
                return 1
        return 1 if errors else 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
