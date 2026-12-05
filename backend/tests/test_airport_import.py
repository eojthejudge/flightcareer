import csv

from sqlalchemy import select

from app.airport_import import DATA_DIR, import_airports
from app.database import get_session
from app.models import Airport


def write_csv(path, fields, rows):
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def test_import_updates_existing_airports_and_is_repeatable(client, tmp_path, capsys):
    airports = tmp_path / "airports.csv"
    runways = tmp_path / "runways.csv"
    write_csv(
        airports,
        ["ident", "type", "name", "latitude_deg", "longitude_deg"],
        [
            {
                "ident": "lszb",
                "type": "small_airport",
                "name": "Bern",
                "latitude_deg": "46.91",
                "longitude_deg": "7.5",
            },
            {
                "ident": "LSZA",
                "type": "small_airport",
                "name": "Lugano",
                "latitude_deg": "46",
                "longitude_deg": "8.9",
            },
            {
                "ident": "BAD",
                "type": "small_airport",
                "name": "Bad",
                "latitude_deg": "91",
                "longitude_deg": "8",
            },
            {
                "ident": "HEL",
                "type": "heliport",
                "name": "Helipad",
                "latitude_deg": "46",
                "longitude_deg": "8",
            },
        ],
    )
    write_csv(
        runways,
        ["airport_ident", "length_ft", "closed"],
        [
            {"airport_ident": "LSZB", "length_ft": "3000", "closed": "0"},
            {"airport_ident": "LSZB", "length_ft": "5000", "closed": "0"},
            {"airport_ident": "LSZB", "length_ft": "9000", "closed": "1"},
            {"airport_ident": "LSZA", "length_ft": "", "closed": "0"},
            {"airport_ident": "LSZA", "length_ft": "invalid", "closed": "0"},
        ],
    )
    generator = client.app.dependency_overrides[get_session]()
    try:
        session = next(generator)
        session.add(Airport(identifier="LSZB", name="Old", latitude=1, longitude=2))
        session.commit()
        for _ in range(2):
            assert import_airports(session, airports, runways) == 2
        session.expire_all()
        result = session.scalars(select(Airport).order_by(Airport.identifier)).all()
        assert [airport.identifier for airport in result] == ["LSZA", "LSZB"]
        assert result[1].name == "Bern"
        assert result[1].latitude == 46.91
        assert result[1].longest_runway_ft == 5000
        assert result[0].longest_runway_ft is None
        errors = capsys.readouterr().err
        assert "invalid airport" in errors and "invalid runway length" in errors
    finally:
        generator.close()


def test_bundled_snapshot_imports(client):
    generator = client.app.dependency_overrides[get_session]()
    try:
        session = next(generator)
        assert (
            import_airports(
                session, DATA_DIR / "airports.csv", DATA_DIR / "runways.csv"
            )
            == 0
        )
        session.expire_all()
        assert session.get(Airport, "LSZA").longest_runway_ft > 0
        assert session.get(Airport, "LSZL").longest_runway_ft > 0
    finally:
        generator.close()
