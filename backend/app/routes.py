import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import assignments, flights, submissions, telemetry
from app.auth import create_access_token, current_user, password_hash
from app.database import get_session, is_unique_violation
from app.models import (
    Aircraft,
    Airport,
    Company,
    CompanyMembership,
    FlightSession,
    FlightRecord,
    LedgerEntry,
    Mission,
    MissionAssignment,
    Pilot,
    TelemetrySummary,
    User,
)
from app.schemas import (
    AddMemberRequest,
    AircraftCreate,
    AircraftPayloadStationsUpdate,
    AircraftPerformanceUpdate,
    AircraftResponse,
    AssignmentOverviewResponse,
    AirportResponse,
    BalanceResponse,
    CompanyResponse,
    FlightPreflightConfigResponse,
    FlightSessionResponse,
    FlightRecordResponse,
    FlightSubmissionResponse,
    LoginRequest,
    LedgerEntryResponse,
    MemberResponse,
    MissionAcceptRequest,
    MissionAssignmentResponse,
    MissionResponse,
    NameRequest,
    PilotResponse,
    RegisterRequest,
    TokenResponse,
    TelemetryBatch,
    TelemetrySummaryResponse,
    UserResponse,
)

router = APIRouter()
Db = Annotated[Session, Depends(get_session)]
AuthenticatedUser = Annotated[User, Depends(current_user)]
dummy_hash = password_hash.hash("not-a-real-user-password")


@router.post("/auth/register", response_model=UserResponse, status_code=201)
def register(body: RegisterRequest, session: Db):
    user = User(username=body.username, password_hash=password_hash.hash(body.password))
    session.add(user)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if not is_unique_violation(exc, "users_username_key"):
            raise
        raise HTTPException(status_code=409, detail="Username already exists") from exc
    return user


@router.post("/auth/login", response_model=TokenResponse)
def login(body: LoginRequest, request: Request, session: Db):
    user = session.scalar(select(User).where(User.username == body.username))
    valid = password_hash.verify(
        body.password, user.password_hash if user is not None else dummy_hash
    )
    if user is None or not valid:
        raise HTTPException(
            status_code=401,
            detail="Invalid username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return TokenResponse(
        access_token=create_access_token(user.id, request.app.state.auth_secret_key)
    )


@router.get("/auth/me", response_model=UserResponse)
def me(user: AuthenticatedUser):
    return user


@router.post("/pilots", response_model=PilotResponse, status_code=201)
def create_pilot(body: NameRequest, session: Db, user: AuthenticatedUser):
    pilot = Pilot(user_id=user.id, name=body.name)
    session.add(pilot)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if not is_unique_violation(exc, "pilots_user_id_key"):
            raise
        raise HTTPException(status_code=409, detail="Pilot already exists") from exc
    return pilot


@router.get("/pilots", response_model=list[PilotResponse])
def list_pilots(session: Db, user: AuthenticatedUser):
    return session.scalars(select(Pilot).where(Pilot.user_id == user.id)).all()


@router.post("/companies", response_model=CompanyResponse, status_code=201)
def create_company(body: NameRequest, session: Db, user: AuthenticatedUser):
    company = Company(name=body.name)
    company.memberships.append(CompanyMembership(user_id=user.id, role="owner"))
    session.add(company)
    session.commit()
    return CompanyResponse(id=company.id, name=company.name, role="owner")


@router.get("/companies", response_model=list[CompanyResponse])
def list_companies(session: Db, user: AuthenticatedUser):
    rows = session.execute(
        select(Company, CompanyMembership.role)
        .join(CompanyMembership, CompanyMembership.company_id == Company.id)
        .where(CompanyMembership.user_id == user.id)
        .order_by(Company.name, Company.id)
    )
    return [
        CompanyResponse(id=company.id, name=company.name, role=role)
        for company, role in rows
    ]


def require_membership(
    session: Session, company_id: uuid.UUID, user_id: uuid.UUID
) -> CompanyMembership:
    membership = session.scalar(
        select(CompanyMembership).where(
            CompanyMembership.company_id == company_id,
            CompanyMembership.user_id == user_id,
        )
    )
    if membership is None:
        raise HTTPException(status_code=404, detail="Company not found")
    return membership


@router.get("/companies/{company_id}/members", response_model=list[MemberResponse])
def list_members(company_id: uuid.UUID, session: Db, user: AuthenticatedUser):
    require_membership(session, company_id, user.id)
    rows = session.execute(
        select(User, CompanyMembership.role)
        .join(CompanyMembership, CompanyMembership.user_id == User.id)
        .where(CompanyMembership.company_id == company_id)
        .order_by(User.username)
    )
    return [
        MemberResponse(id=member.id, username=member.username, role=role)
        for member, role in rows
    ]


@router.post(
    "/companies/{company_id}/members",
    response_model=MemberResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_member(
    company_id: uuid.UUID, body: AddMemberRequest, session: Db, user: AuthenticatedUser
):
    membership = require_membership(session, company_id, user.id)
    if membership.role != "owner":
        raise HTTPException(status_code=403, detail="Company owner required")
    member = session.scalar(select(User).where(User.username == body.username))
    if member is None:
        raise HTTPException(status_code=404, detail="User not found")
    session.add(
        CompanyMembership(company_id=company_id, user_id=member.id, role="member")
    )
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if not is_unique_violation(exc, "uq_company_membership"):
            raise
        raise HTTPException(status_code=409, detail="User is already a member") from exc
    return MemberResponse(id=member.id, username=member.username, role="member")


@router.get("/airports", response_model=list[AirportResponse])
def list_airports(session: Db, user: AuthenticatedUser):
    return session.scalars(select(Airport).order_by(Airport.identifier)).all()


@router.post("/aircraft", response_model=AircraftResponse, status_code=201)
def create_aircraft(body: AircraftCreate, session: Db, user: AuthenticatedUser):
    if body.company_id is not None:
        membership = require_membership(session, body.company_id, user.id)
        if membership.role != "owner":
            raise HTTPException(status_code=403, detail="Company owner required")
    if session.get(Airport, body.airport_identifier) is None:
        raise HTTPException(status_code=404, detail="Airport not found")

    aircraft = Aircraft(
        registration=body.registration,
        aircraft_type=body.aircraft_type,
        airport_identifier=body.airport_identifier,
        company_id=body.company_id,
        owner_user_id=user.id if body.company_id is None else None,
        passenger_station_indexes=body.passenger_station_indexes,
        cargo_station_indexes=body.cargo_station_indexes,
    )
    session.add(aircraft)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if not is_unique_violation(exc, "aircraft_registration_key"):
            raise
        raise HTTPException(
            status_code=409, detail="Registration already exists"
        ) from exc
    return aircraft


@router.get("/aircraft", response_model=list[AircraftResponse])
def list_aircraft(session: Db, user: AuthenticatedUser):
    company_ids = select(CompanyMembership.company_id).where(
        CompanyMembership.user_id == user.id
    )
    return session.scalars(
        select(Aircraft)
        .where(
            or_(Aircraft.owner_user_id == user.id, Aircraft.company_id.in_(company_ids))
        )
        .order_by(Aircraft.registration)
    ).all()


@router.put("/aircraft/{aircraft_id}/payload-stations", response_model=AircraftResponse)
def update_aircraft_payload_stations(
    aircraft_id: uuid.UUID,
    body: AircraftPayloadStationsUpdate,
    session: Db,
    user: AuthenticatedUser,
):
    aircraft = session.scalar(
        select(Aircraft).where(Aircraft.id == aircraft_id).with_for_update()
    )
    if aircraft is None:
        raise HTTPException(status_code=404, detail="Aircraft not found")
    if aircraft.company_id is not None:
        membership = require_membership(session, aircraft.company_id, user.id)
        if membership.role != "owner":
            raise HTTPException(status_code=403, detail="Company owner required")
    elif aircraft.owner_user_id != user.id:
        raise HTTPException(status_code=404, detail="Aircraft not found")
    if aircraft.status not in ("available", "reserved"):
        raise HTTPException(
            status_code=409,
            detail="Payload stations can only be changed before the aircraft is in flight",
        )

    aircraft.passenger_station_indexes = body.passenger_station_indexes
    aircraft.cargo_station_indexes = body.cargo_station_indexes
    session.commit()
    return aircraft


@router.put("/aircraft/{aircraft_id}/performance", response_model=AircraftResponse)
def update_aircraft_performance(
    aircraft_id: uuid.UUID,
    body: AircraftPerformanceUpdate,
    session: Db,
    user: AuthenticatedUser,
):
    aircraft = session.scalar(
        select(Aircraft).where(Aircraft.id == aircraft_id).with_for_update()
    )
    if aircraft is None:
        raise HTTPException(status_code=404, detail="Aircraft not found")
    if aircraft.company_id is not None:
        membership = require_membership(session, aircraft.company_id, user.id)
        if membership.role != "owner":
            raise HTTPException(status_code=403, detail="Company owner required")
    elif aircraft.owner_user_id != user.id:
        raise HTTPException(status_code=404, detail="Aircraft not found")
    if aircraft.status != "available":
        raise HTTPException(status_code=409, detail="Aircraft must be available")
    for key, value in body.model_dump().items():
        setattr(aircraft, key, value)
    session.commit()
    return aircraft


@router.get("/missions", response_model=list[MissionResponse])
def list_missions(session: Db, user: AuthenticatedUser):
    return session.scalars(
        select(Mission)
        .where(
            ~select(MissionAssignment.id)
            .where(MissionAssignment.mission_id == Mission.id)
            .exists()
        )
        .order_by(Mission.reference)
    ).all()


@router.post(
    "/missions/{mission_id}/accept",
    response_model=MissionAssignmentResponse,
    status_code=201,
)
def accept_mission(
    mission_id: uuid.UUID,
    body: MissionAcceptRequest,
    session: Db,
    user: AuthenticatedUser,
):
    errors = {
        assignments.PilotRequired: (409, "Create a pilot before accepting a mission"),
        assignments.MissionNotFound: (404, "Mission not found"),
        assignments.MissionUnavailable: (409, "Mission is already assigned"),
        assignments.AircraftNotFound: (404, "Aircraft not found"),
        assignments.AircraftUnavailable: (409, "Aircraft is not available"),
        assignments.AircraftWrongLocation: (
            409,
            "Aircraft is not at the departure airport",
        ),
        assignments.AircraftUnsuitable: (
            409,
            "Aircraft profile, payload, range, or runway requirements do not meet the generated mission",
        ),
    }
    try:
        return assignments.accept_mission(
            session, user.id, mission_id, body.aircraft_id
        )
    except assignments.AssignmentError as exc:
        code, detail = errors[type(exc)]
        raise HTTPException(status_code=code, detail=detail) from exc


@router.get("/assignments", response_model=list[AssignmentOverviewResponse])
def list_assignments(session: Db, user: AuthenticatedUser):
    rows = session.execute(
        select(MissionAssignment, Mission, Aircraft, FlightSession)
        .join(Pilot, MissionAssignment.pilot_id == Pilot.id)
        .join(Mission, MissionAssignment.mission_id == Mission.id)
        .join(Aircraft, MissionAssignment.aircraft_id == Aircraft.id)
        .outerjoin(FlightSession, FlightSession.assignment_id == MissionAssignment.id)
        .where(Pilot.user_id == user.id)
        .order_by(MissionAssignment.id)
    )
    return [
        AssignmentOverviewResponse(
            id=assignment.id,
            mission_id=mission.id,
            pilot_id=assignment.pilot_id,
            aircraft_id=aircraft.id,
            mission_reference=mission.reference,
            title=mission.title,
            kind=mission.kind,
            departure_airport=mission.departure_airport,
            arrival_airport=mission.arrival_airport,
            reward_minor_units=mission.reward_minor_units,
            currency=mission.currency,
            aircraft_registration=aircraft.registration,
            flight_session_id=flight.id if flight else None,
            flight_status=flight.status if flight else None,
        )
        for assignment, mission, aircraft, flight in rows
    ]


@router.post(
    "/assignments/{assignment_id}/flight-session",
    response_model=FlightSessionResponse,
    status_code=201,
)
def create_flight_session(
    assignment_id: uuid.UUID, response: Response, session: Db, user: AuthenticatedUser
):
    try:
        flight, created = flights.create_flight_session(session, user.id, assignment_id)
    except flights.AssignmentNotFound as exc:
        raise HTTPException(status_code=404, detail="Assignment not found") from exc
    except flights.InvalidReservation as exc:
        raise HTTPException(
            status_code=409, detail="Aircraft reservation is no longer valid"
        ) from exc
    if not created:
        response.status_code = 200
    return flight


@router.get("/flight-sessions/{flight_id}", response_model=FlightSessionResponse)
def get_flight_session(flight_id: uuid.UUID, session: Db, user: AuthenticatedUser):
    flight = session.scalar(
        select(FlightSession)
        .join(MissionAssignment, FlightSession.assignment_id == MissionAssignment.id)
        .join(Pilot, MissionAssignment.pilot_id == Pilot.id)
        .where(FlightSession.id == flight_id, Pilot.user_id == user.id)
    )
    if flight is None:
        raise HTTPException(status_code=404, detail="Flight session not found")
    return flight


@router.get(
    "/flight-sessions/{flight_id}/preflight-config",
    response_model=FlightPreflightConfigResponse,
)
def get_flight_preflight_config(
    flight_id: uuid.UUID, session: Db, user: AuthenticatedUser
):
    row = session.execute(
        select(FlightSession, Mission, Aircraft)
        .join(MissionAssignment, FlightSession.assignment_id == MissionAssignment.id)
        .join(Pilot, MissionAssignment.pilot_id == Pilot.id)
        .join(Mission, MissionAssignment.mission_id == Mission.id)
        .join(Aircraft, MissionAssignment.aircraft_id == Aircraft.id)
        .where(FlightSession.id == flight_id, Pilot.user_id == user.id)
    ).one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Flight session not found")
    flight, mission, aircraft = row
    return FlightPreflightConfigResponse(
        flight_session_id=flight.id,
        aircraft_registration=aircraft.registration,
        passenger_station_indexes=aircraft.passenger_station_indexes,
        cargo_station_indexes=aircraft.cargo_station_indexes,
        mission_kind=mission.kind,
        passenger_count=mission.passenger_count,
        cargo_kg=mission.cargo_kg,
    )


@router.post(
    "/flight-sessions/{flight_id}/telemetry", response_model=TelemetrySummaryResponse
)
def upload_telemetry(
    flight_id: uuid.UUID, body: TelemetryBatch, session: Db, user: AuthenticatedUser
):
    try:
        return telemetry.ingest(session, user.id, flight_id, body)
    except telemetry.FlightNotFound as exc:
        raise HTTPException(status_code=404, detail="Flight session not found") from exc
    except telemetry.FlightNotWritable as exc:
        raise HTTPException(
            status_code=409, detail="Flight cannot receive telemetry"
        ) from exc
    except telemetry.InvalidReservation as exc:
        raise HTTPException(
            status_code=409, detail="Aircraft reservation is no longer valid"
        ) from exc
    except telemetry.PreflightFailed as exc:
        raise HTTPException(
            status_code=409, detail=f"Preflight check failed: {exc}"
        ) from exc
    except telemetry.OutOfOrder as exc:
        raise HTTPException(
            status_code=409,
            detail="Sample timestamps must be later than the latest accepted sample",
        ) from exc


@router.get(
    "/flight-sessions/{flight_id}/telemetry", response_model=TelemetrySummaryResponse
)
def get_telemetry(flight_id: uuid.UUID, session: Db, user: AuthenticatedUser):
    summary = session.scalar(
        select(TelemetrySummary)
        .join(FlightSession, TelemetrySummary.flight_session_id == FlightSession.id)
        .join(MissionAssignment, FlightSession.assignment_id == MissionAssignment.id)
        .join(Pilot, MissionAssignment.pilot_id == Pilot.id)
        .where(FlightSession.id == flight_id, Pilot.user_id == user.id)
    )
    if summary is None:
        raise HTTPException(status_code=404, detail="Telemetry summary not found")
    return summary


@router.post(
    "/flight-sessions/{flight_id}/submit", response_model=FlightSubmissionResponse
)
def submit_flight(flight_id: uuid.UUID, session: Db, user: AuthenticatedUser):
    try:
        return submissions.submit(session, user.id, flight_id)
    except submissions.FlightNotFound as exc:
        raise HTTPException(status_code=404, detail="Flight session not found") from exc
    except submissions.FlightNotSubmittable as exc:
        raise HTTPException(
            status_code=409, detail="Flight is not ready for submission"
        ) from exc
    except submissions.NotLanded as exc:
        raise HTTPException(
            status_code=409,
            detail="Latest telemetry must show the aircraft on the ground",
        ) from exc
    except submissions.NotAtArrival as exc:
        raise HTTPException(
            status_code=409, detail="Aircraft is not at the arrival airport"
        ) from exc
    except submissions.InvalidAircraftState as exc:
        raise HTTPException(
            status_code=409, detail="Aircraft state is no longer valid"
        ) from exc


@router.get("/flight-records", response_model=list[FlightRecordResponse])
def list_flight_records(session: Db, user: AuthenticatedUser):
    return session.scalars(
        select(FlightRecord)
        .join(FlightSession, FlightRecord.flight_session_id == FlightSession.id)
        .join(MissionAssignment, FlightSession.assignment_id == MissionAssignment.id)
        .join(Pilot, MissionAssignment.pilot_id == Pilot.id)
        .where(Pilot.user_id == user.id)
        .order_by(FlightRecord.accepted_at, FlightRecord.flight_session_id)
    ).all()


@router.get("/ledger", response_model=list[LedgerEntryResponse])
def list_pilot_ledger(session: Db, user: AuthenticatedUser):
    return session.scalars(
        select(LedgerEntry)
        .join(Pilot, LedgerEntry.pilot_id == Pilot.id)
        .where(Pilot.user_id == user.id)
        .order_by(LedgerEntry.created_at, LedgerEntry.id)
    ).all()


@router.get("/balances", response_model=list[BalanceResponse])
def pilot_balances(session: Db, user: AuthenticatedUser):
    rows = session.execute(
        select(LedgerEntry.currency, func.sum(LedgerEntry.amount_minor_units))
        .join(Pilot, LedgerEntry.pilot_id == Pilot.id)
        .where(Pilot.user_id == user.id)
        .group_by(LedgerEntry.currency)
        .order_by(LedgerEntry.currency)
    )
    return [
        BalanceResponse(currency=currency, amount_minor_units=int(total))
        for currency, total in rows
    ]


@router.get("/companies/{company_id}/ledger", response_model=list[LedgerEntryResponse])
def list_company_ledger(company_id: uuid.UUID, session: Db, user: AuthenticatedUser):
    require_membership(session, company_id, user.id)
    return session.scalars(
        select(LedgerEntry)
        .where(LedgerEntry.company_id == company_id)
        .order_by(LedgerEntry.created_at, LedgerEntry.id)
    ).all()


@router.get("/companies/{company_id}/balances", response_model=list[BalanceResponse])
def company_balances(company_id: uuid.UUID, session: Db, user: AuthenticatedUser):
    require_membership(session, company_id, user.id)
    rows = session.execute(
        select(LedgerEntry.currency, func.sum(LedgerEntry.amount_minor_units))
        .where(LedgerEntry.company_id == company_id)
        .group_by(LedgerEntry.currency)
        .order_by(LedgerEntry.currency)
    )
    return [
        BalanceResponse(currency=currency, amount_minor_units=int(total))
        for currency, total in rows
    ]
