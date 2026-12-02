"""Operator commands for inspecting submitted flights."""

import argparse
import json
import sys
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import create_database_engine
from app.models import (
    Aircraft,
    FlightSession,
    FlightSubmission,
    Mission,
    MissionAssignment,
    Pilot,
    TelemetrySummary,
    User,
)
from app.schemas import (
    AircraftResponse,
    FlightSessionResponse,
    FlightSubmissionResponse,
    MissionResponse,
    PilotResponse,
    TelemetrySummaryResponse,
    UserResponse,
)


def bounded_limit(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if not 1 <= number <= 100:
        raise argparse.ArgumentTypeError("must be between 1 and 100")
    return number


def nonnegative_offset(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if number < 0:
        raise argparse.ArgumentTypeError("must be nonnegative")
    return number


def submitted_flights():
    return (
        select(FlightSession, FlightSubmission, Pilot, User, Mission, Aircraft)
        .join(FlightSubmission, FlightSubmission.flight_session_id == FlightSession.id)
        .join(MissionAssignment, FlightSession.assignment_id == MissionAssignment.id)
        .join(Pilot, MissionAssignment.pilot_id == Pilot.id)
        .join(User, Pilot.user_id == User.id)
        .join(Mission, MissionAssignment.mission_id == Mission.id)
        .join(Aircraft, MissionAssignment.aircraft_id == Aircraft.id)
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect submitted flights")
    commands = parser.add_subparsers(dest="command", required=True)
    queue = commands.add_parser("list", help="List flights awaiting review")
    queue.add_argument("--limit", type=bounded_limit, default=50)
    queue.add_argument("--offset", type=nonnegative_offset, default=0)
    details = commands.add_parser("show", help="Show a submitted flight's evidence")
    details.add_argument("flight_id", type=uuid.UUID)
    args = parser.parse_args()

    engine = create_database_engine()
    try:
        with Session(engine) as session:
            if args.command == "list":
                rows = session.execute(
                    submitted_flights()
                    .where(FlightSession.status == "submitted")
                    .order_by(FlightSubmission.submitted_at, FlightSession.id)
                    .limit(args.limit)
                    .offset(args.offset)
                ).all()
                output = [
                    {
                        "flight_id": str(flight.id),
                        "submitted_at": submission.submitted_at.isoformat(),
                        "pilot": pilot.name,
                        "username": user.username,
                        "mission_reference": mission.reference,
                        "aircraft_registration": aircraft.registration,
                        "review_reasons": submission.review_reasons,
                    }
                    for flight, submission, pilot, user, mission, aircraft in rows
                ]
            else:
                row = session.execute(
                    submitted_flights().where(FlightSession.id == args.flight_id)
                ).one_or_none()
                if row is None:
                    print("Submitted flight not found", file=sys.stderr)
                    return 1
                flight, submission, pilot, user, mission, aircraft = row
                summary = session.get(TelemetrySummary, flight.id)
                if summary is None:
                    print(
                        "Telemetry summary missing for submitted flight",
                        file=sys.stderr,
                    )
                    return 1
                output = {
                    "flight": FlightSessionResponse.model_validate(flight).model_dump(
                        mode="json"
                    ),
                    "submission": FlightSubmissionResponse.model_validate(
                        submission
                    ).model_dump(mode="json"),
                    "pilot": PilotResponse.model_validate(pilot).model_dump(
                        mode="json"
                    ),
                    "user": UserResponse.model_validate(user).model_dump(mode="json"),
                    "mission": MissionResponse.model_validate(mission).model_dump(
                        mode="json"
                    ),
                    "aircraft": AircraftResponse.model_validate(aircraft).model_dump(
                        mode="json"
                    ),
                    "telemetry": TelemetrySummaryResponse.model_validate(
                        summary
                    ).model_dump(mode="json"),
                }
            print(json.dumps(output, indent=2))
            return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
