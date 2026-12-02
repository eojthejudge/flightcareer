import uuid

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import (
    Aircraft,
    CompanyMembership,
    FlightSession,
    Mission,
    MissionAssignment,
    Pilot,
)


class AssignmentNotFound(Exception):
    pass


class InvalidReservation(Exception):
    pass


def create_flight_session(
    session: Session, user_id: uuid.UUID, assignment_id: uuid.UUID
) -> tuple[FlightSession, bool]:
    assignment = session.scalar(
        select(MissionAssignment)
        .join(Pilot, Pilot.id == MissionAssignment.pilot_id)
        .where(MissionAssignment.id == assignment_id, Pilot.user_id == user_id)
        .with_for_update(of=MissionAssignment)
    )
    if assignment is None:
        raise AssignmentNotFound

    existing = session.scalar(
        select(FlightSession).where(FlightSession.assignment_id == assignment.id)
    )
    if existing is not None:
        return existing, False

    company_ids = select(CompanyMembership.company_id).where(
        CompanyMembership.user_id == user_id
    )
    aircraft = session.scalar(
        select(Aircraft)
        .where(
            Aircraft.id == assignment.aircraft_id,
            or_(
                Aircraft.owner_user_id == user_id, Aircraft.company_id.in_(company_ids)
            ),
        )
        .with_for_update()
    )
    mission = session.get(Mission, assignment.mission_id)
    if (
        aircraft is None
        or aircraft.status != "reserved"
        or mission is None
        or aircraft.airport_identifier != mission.departure_airport
    ):
        raise InvalidReservation

    flight = FlightSession(assignment_id=assignment.id)
    session.add(flight)
    session.commit()
    return flight, True
