import uuid

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import Aircraft, CompanyMembership, Mission, MissionAssignment, Pilot
from app.mission_generator import aircraft_suitable


class AssignmentError(Exception):
    pass


class PilotRequired(AssignmentError):
    pass


class MissionNotFound(AssignmentError):
    pass


class MissionUnavailable(AssignmentError):
    pass


class AircraftNotFound(AssignmentError):
    pass


class AircraftUnavailable(AssignmentError):
    pass


class AircraftWrongLocation(AssignmentError):
    pass


class AircraftUnsuitable(AssignmentError):
    pass


def accept_mission(
    session: Session, user_id: uuid.UUID, mission_id: uuid.UUID, aircraft_id: uuid.UUID
) -> MissionAssignment:
    pilot = session.scalar(select(Pilot).where(Pilot.user_id == user_id))
    if pilot is None:
        raise PilotRequired

    mission = session.scalar(
        select(Mission).where(Mission.id == mission_id).with_for_update()
    )
    if mission is None:
        raise MissionNotFound
    if session.scalar(
        select(MissionAssignment.id).where(MissionAssignment.mission_id == mission_id)
    ):
        raise MissionUnavailable

    company_ids = select(CompanyMembership.company_id).where(
        CompanyMembership.user_id == user_id
    )
    aircraft = session.scalar(
        select(Aircraft)
        .where(
            Aircraft.id == aircraft_id,
            or_(
                Aircraft.owner_user_id == user_id, Aircraft.company_id.in_(company_ids)
            ),
        )
        .with_for_update()
    )
    if aircraft is None:
        raise AircraftNotFound
    if aircraft.status != "available":
        raise AircraftUnavailable
    if aircraft.airport_identifier != mission.departure_airport:
        raise AircraftWrongLocation
    if mission.generated and not aircraft_suitable(session, aircraft, mission):
        raise AircraftUnsuitable

    aircraft.status = "reserved"
    assignment = MissionAssignment(
        mission_id=mission.id, pilot_id=pilot.id, aircraft_id=aircraft.id
    )
    session.add(assignment)
    session.commit()
    return assignment
