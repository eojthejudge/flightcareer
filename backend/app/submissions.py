import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Airport,
    Aircraft,
    FlightRecord,
    FlightSession,
    FlightSubmission,
    LedgerEntry,
    Mission,
    MissionAssignment,
    Pilot,
    TelemetrySummary,
)
from app.schemas import TelemetrySample
from app.telemetry import distance_nm

AIRPORT_RADIUS_NM = 3.0


class FlightNotFound(Exception):
    pass


class FlightNotSubmittable(Exception):
    pass


class NotLanded(Exception):
    pass


class NotAtArrival(Exception):
    pass


class InvalidAircraftState(Exception):
    pass


def settle_flight(
    session: Session,
    flight: FlightSession,
    assignment: MissionAssignment,
    mission: Mission,
    aircraft: Aircraft,
) -> None:
    if (
        aircraft.status != "in_flight"
        or aircraft.airport_identifier != mission.departure_airport
    ):
        raise InvalidAircraftState
    session.add(FlightRecord(flight_session_id=flight.id))
    pilot_reward = mission.reward_minor_units
    if aircraft.company_id is not None:
        pilot_reward = mission.reward_minor_units // 5
        company_reward = mission.reward_minor_units - pilot_reward
        if company_reward:
            session.add(
                LedgerEntry(
                    flight_session_id=flight.id,
                    recipient_kind="company",
                    company_id=aircraft.company_id,
                    amount_minor_units=company_reward,
                    currency=mission.currency,
                )
            )
    if pilot_reward:
        session.add(
            LedgerEntry(
                flight_session_id=flight.id,
                recipient_kind="pilot",
                pilot_id=assignment.pilot_id,
                amount_minor_units=pilot_reward,
                currency=mission.currency,
            )
        )
    aircraft.airport_identifier = mission.arrival_airport
    aircraft.status = "available"
    flight.status = "accepted"


def submit(
    session: Session, user_id: uuid.UUID, flight_id: uuid.UUID
) -> FlightSubmission:
    flight = session.scalar(
        select(FlightSession)
        .join(MissionAssignment, FlightSession.assignment_id == MissionAssignment.id)
        .join(Pilot, MissionAssignment.pilot_id == Pilot.id)
        .where(FlightSession.id == flight_id, Pilot.user_id == user_id)
        .with_for_update(of=FlightSession)
    )
    if flight is None:
        raise FlightNotFound
    existing = session.get(FlightSubmission, flight.id)
    if existing is not None:
        return existing
    summary = session.get(TelemetrySummary, flight.id)
    if flight.status != "in_progress" or summary is None:
        raise FlightNotSubmittable

    assignment = session.get(MissionAssignment, flight.assignment_id)
    mission = session.get(Mission, assignment.mission_id)
    departure = session.get(Airport, mission.departure_airport)
    arrival = session.get(Airport, mission.arrival_airport)
    first = TelemetrySample.model_validate(summary.first_sample)
    latest = TelemetrySample.model_validate(summary.latest_sample)
    start_distance = distance_nm(
        first.latitude, first.longitude, departure.latitude, departure.longitude
    )
    end_distance = distance_nm(
        latest.latitude, latest.longitude, arrival.latitude, arrival.longitude
    )
    if not latest.on_ground:
        raise NotLanded
    if end_distance > AIRPORT_RADIUS_NM:
        raise NotAtArrival

    reasons = []
    if not first.on_ground:
        reasons.append("departure_not_on_ground")
    if start_distance > AIRPORT_RADIUS_NM:
        reasons.append("departure_too_far")
    if summary.airborne_seen is False:
        reasons.append("no_airborne_sample")
    elif summary.airborne_seen is None:
        reasons.append("airborne_history_incomplete")
    if summary.gap_count:
        reasons.append("telemetry_gaps")
    if summary.jump_count:
        reasons.append("position_jumps")
    if summary.implausible_speed_seen is True:
        reasons.append("implausible_speed")
    elif summary.implausible_speed_seen is None:
        reasons.append("speed_history_incomplete")

    submission = FlightSubmission(
        flight_session_id=flight.id,
        departure_distance_nm=start_distance,
        arrival_distance_nm=end_distance,
        review_reasons=reasons,
    )
    flight.status = "submitted"
    session.add(submission)
    if not reasons:
        aircraft = session.scalar(
            select(Aircraft)
            .where(Aircraft.id == assignment.aircraft_id)
            .with_for_update()
        )
        if aircraft is None or (
            aircraft.company_id is None and aircraft.owner_user_id != user_id
        ):
            raise InvalidAircraftState
        settle_flight(session, flight, assignment, mission, aircraft)
    session.commit()
    return submission
