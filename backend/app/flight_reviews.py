import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import submissions
from app.models import (
    Aircraft,
    FlightReview,
    FlightSession,
    FlightSubmission,
    Mission,
    MissionAssignment,
    TelemetrySummary,
)


class FlightNotFound(Exception):
    pass


class FlightNotReviewable(Exception):
    pass


class DecisionConflict(Exception):
    pass


class InvalidAircraftState(Exception):
    pass


def decide(
    session: Session,
    flight_id: uuid.UUID,
    decision: str,
    reviewed_by: str,
    reason: str,
) -> FlightReview:
    flight = session.scalar(
        select(FlightSession).where(FlightSession.id == flight_id).with_for_update()
    )
    if flight is None:
        raise FlightNotFound

    existing = session.get(FlightReview, flight.id)
    if existing is not None:
        if existing.decision != decision:
            raise DecisionConflict
        return existing

    submission = session.get(FlightSubmission, flight.id)
    summary = session.get(TelemetrySummary, flight.id)
    if (
        flight.status != "submitted"
        or submission is None
        or not submission.review_reasons
        or summary is None
    ):
        raise FlightNotReviewable

    assignment = session.get(MissionAssignment, flight.assignment_id)
    mission = session.get(Mission, assignment.mission_id)
    aircraft = session.scalar(
        select(Aircraft).where(Aircraft.id == assignment.aircraft_id).with_for_update()
    )
    if (
        aircraft is None
        or aircraft.status != "in_flight"
        or aircraft.airport_identifier != mission.departure_airport
    ):
        raise InvalidAircraftState

    review = FlightReview(
        flight_session_id=flight.id,
        decision=decision,
        reviewed_by=reviewed_by,
        reason=reason,
    )
    session.add(review)
    if decision == "accepted":
        submissions.settle_flight(session, flight, assignment, mission, aircraft)
    else:
        aircraft.airport_identifier = mission.arrival_airport
        aircraft.status = "available"
        flight.status = "rejected"

    session.commit()
    return review
