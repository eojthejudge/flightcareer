import math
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
    TelemetrySummary,
)
from app.schemas import TelemetryBatch, TelemetrySample

MAX_GAP_SECONDS = 120
MAX_POSITION_SPEED_KNOTS = 1500
MAX_GROUND_SPEED_KNOTS = 250
EARTH_RADIUS_NM = 3440.065


class FlightNotFound(Exception):
    pass


class FlightNotWritable(Exception):
    pass


class InvalidReservation(Exception):
    pass


class OutOfOrder(Exception):
    pass


def distance_nm(
    latitude1: float, longitude1: float, latitude2: float, longitude2: float
) -> float:
    lat1, lat2 = math.radians(latitude1), math.radians(latitude2)
    dlat = lat2 - lat1
    dlon = math.radians(longitude2 - longitude1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    )
    return 2 * EARTH_RADIUS_NM * math.asin(math.sqrt(min(1.0, max(0.0, a))))


def transition(first: TelemetrySample, second: TelemetrySample) -> dict:
    elapsed = (second.timestamp - first.timestamp).total_seconds()
    distance = distance_nm(
        first.latitude, first.longitude, second.latitude, second.longitude
    )
    return {
        "from_sample": first.model_dump(mode="json"),
        "to_sample": second.model_dump(mode="json"),
        "elapsed_seconds": elapsed,
        "calculated_speed_knots": distance * 3600 / elapsed,
    }


def ingest(
    session: Session, user_id: uuid.UUID, flight_id: uuid.UUID, batch: TelemetryBatch
) -> TelemetrySummary:
    flight = session.scalar(
        select(FlightSession)
        .join(MissionAssignment, FlightSession.assignment_id == MissionAssignment.id)
        .join(Pilot, MissionAssignment.pilot_id == Pilot.id)
        .where(FlightSession.id == flight_id, Pilot.user_id == user_id)
        .with_for_update(of=FlightSession)
    )
    if flight is None:
        raise FlightNotFound
    if flight.status not in ("created", "in_progress"):
        raise FlightNotWritable
    summary = session.get(TelemetrySummary, flight.id)
    previous = (
        TelemetrySample.model_validate(summary.latest_sample) if summary else None
    )
    if previous and batch.samples[0].timestamp <= previous.timestamp:
        raise OutOfOrder

    if flight.status == "created":
        assignment = session.get(MissionAssignment, flight.assignment_id)
        company_ids = select(CompanyMembership.company_id).where(
            CompanyMembership.user_id == user_id
        )
        aircraft = session.scalar(
            select(Aircraft)
            .where(
                Aircraft.id == assignment.aircraft_id,
                or_(
                    Aircraft.owner_user_id == user_id,
                    Aircraft.company_id.in_(company_ids),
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
        aircraft.status = "in_flight"
        flight.status = "in_progress"
    elif summary is None:
        raise FlightNotWritable

    if summary is None:
        first = batch.samples[0].model_dump(mode="json")
        summary = TelemetrySummary(
            flight_session_id=flight.id,
            sample_count=0,
            first_sample=first,
            latest_sample=first,
            gap_count=0,
            jump_count=0,
            airborne_seen=False,
            implausible_speed_seen=False,
        )
        session.add(summary)

    for sample in batch.samples:
        if not sample.on_ground:
            summary.airborne_seen = True
        if sample.groundspeed_knots > MAX_POSITION_SPEED_KNOTS or (
            sample.on_ground and sample.groundspeed_knots > MAX_GROUND_SPEED_KNOTS
        ):
            summary.implausible_speed_seen = True
            if summary.first_implausible_speed is None:
                summary.first_implausible_speed = sample.model_dump(mode="json")
        if previous is not None:
            event = transition(previous, sample)
            if event["elapsed_seconds"] > MAX_GAP_SECONDS:
                summary.gap_count += 1
                if summary.first_gap is None:
                    summary.first_gap = event
            if event["calculated_speed_knots"] > MAX_POSITION_SPEED_KNOTS:
                summary.jump_count += 1
                if summary.first_jump is None:
                    summary.first_jump = event
        previous = sample
    summary.sample_count += len(batch.samples)
    summary.latest_sample = batch.samples[-1].model_dump(mode="json")
    session.commit()
    return summary
