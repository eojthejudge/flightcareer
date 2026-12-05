import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    username: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)


class Pilot(Base):
    __tablename__ = "pilots"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)


class Company(Base):
    __tablename__ = "companies"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    memberships: Mapped[list["CompanyMembership"]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )


class CompanyMembership(Base):
    __tablename__ = "company_memberships"
    __table_args__ = (
        UniqueConstraint("company_id", "user_id", name="uq_company_membership"),
        CheckConstraint("role IN ('owner', 'member')", name="ck_company_member_role"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    company: Mapped[Company] = relationship(back_populates="memberships")


class Airport(Base):
    __tablename__ = "airports"
    __table_args__ = (
        CheckConstraint(
            "latitude >= -90 AND latitude <= 90", name="ck_airport_latitude"
        ),
        CheckConstraint(
            "longitude >= -180 AND longitude <= 180", name="ck_airport_longitude"
        ),
        CheckConstraint(
            "longest_runway_ft IS NULL OR longest_runway_ft > 0",
            name="ck_airport_longest_runway",
        ),
    )

    identifier: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    longest_runway_ft: Mapped[int | None] = mapped_column(Integer)


class Aircraft(Base):
    __tablename__ = "aircraft"
    __table_args__ = (
        CheckConstraint(
            "(owner_user_id IS NOT NULL AND company_id IS NULL) OR "
            "(owner_user_id IS NULL AND company_id IS NOT NULL)",
            name="ck_aircraft_owner",
        ),
        CheckConstraint(
            "status IN ('available', 'reserved', 'in_flight', 'maintenance')",
            name="ck_aircraft_status",
        ),
        CheckConstraint(
            "(passenger_capacity IS NULL AND cargo_capacity_kg IS NULL AND "
            "minimum_runway_ft IS NULL AND range_nm IS NULL) OR "
            "(passenger_capacity IS NOT NULL AND passenger_capacity >= 0 AND "
            "cargo_capacity_kg IS NOT NULL AND cargo_capacity_kg >= 0 AND "
            "minimum_runway_ft IS NOT NULL AND minimum_runway_ft > 0 AND "
            "range_nm IS NOT NULL AND range_nm > 0)",
            name="ck_aircraft_performance_profile",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    registration: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    aircraft_type: Mapped[str] = mapped_column(String(100), nullable=False)
    airport_identifier: Mapped[str] = mapped_column(
        ForeignKey("airports.identifier"), nullable=False
    )
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"), index=True
    )
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("companies.id"), index=True
    )
    passenger_station_indexes: Mapped[list[int]] = mapped_column(
        JSON, nullable=False, default=list
    )
    cargo_station_indexes: Mapped[list[int]] = mapped_column(
        JSON, nullable=False, default=list
    )
    passenger_capacity: Mapped[int | None] = mapped_column(Integer)
    cargo_capacity_kg: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    minimum_runway_ft: Mapped[int | None] = mapped_column(Integer)
    range_nm: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="available")


class Mission(Base):
    __tablename__ = "missions"
    __table_args__ = (
        CheckConstraint(
            "departure_airport != arrival_airport", name="ck_mission_distinct_airports"
        ),
        CheckConstraint("reward_minor_units > 0", name="ck_mission_reward"),
        CheckConstraint(
            "(kind = 'passenger' AND passenger_count IS NOT NULL AND "
            "passenger_count > 0 AND cargo_kg IS NULL) OR "
            "(kind = 'cargo' AND cargo_kg IS NOT NULL AND cargo_kg > 0 "
            "AND passenger_count IS NULL)",
            name="ck_mission_payload",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    reference: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(100), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    departure_airport: Mapped[str] = mapped_column(
        ForeignKey("airports.identifier"), nullable=False
    )
    arrival_airport: Mapped[str] = mapped_column(
        ForeignKey("airports.identifier"), nullable=False
    )
    reward_minor_units: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    passenger_count: Mapped[int | None] = mapped_column(Integer)
    cargo_kg: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    generated: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )


class MissionAssignment(Base):
    __tablename__ = "mission_assignments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    mission_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("missions.id"), unique=True, nullable=False
    )
    pilot_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("pilots.id"), index=True, nullable=False
    )
    aircraft_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("aircraft.id"), index=True, nullable=False
    )


class FlightSession(Base):
    __tablename__ = "flight_sessions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('created', 'in_progress', 'submitted', 'accepted', 'rejected')",
            name="ck_flight_session_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    assignment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("mission_assignments.id"), unique=True, nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="created")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class TelemetrySummary(Base):
    __tablename__ = "telemetry_summaries"

    flight_session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("flight_sessions.id"), primary_key=True
    )
    sample_count: Mapped[int] = mapped_column(BigInteger, nullable=False)
    first_sample: Mapped[dict] = mapped_column(JSON, nullable=False)
    latest_sample: Mapped[dict] = mapped_column(JSON, nullable=False)
    gap_count: Mapped[int] = mapped_column(BigInteger, nullable=False)
    jump_count: Mapped[int] = mapped_column(BigInteger, nullable=False)
    first_gap: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    first_jump: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    airborne_seen: Mapped[bool | None] = mapped_column(Boolean)
    implausible_speed_seen: Mapped[bool | None] = mapped_column(Boolean)
    first_implausible_speed: Mapped[dict | None] = mapped_column(
        JSON(none_as_null=True)
    )


class FlightSubmission(Base):
    __tablename__ = "flight_submissions"

    flight_session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("flight_sessions.id"), primary_key=True
    )
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    departure_distance_nm: Mapped[float] = mapped_column(Float, nullable=False)
    arrival_distance_nm: Mapped[float] = mapped_column(Float, nullable=False)
    review_reasons: Mapped[list[str]] = mapped_column(JSON, nullable=False)


class FlightRecord(Base):
    __tablename__ = "flight_records"

    flight_session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("flight_submissions.flight_session_id"), primary_key=True
    )
    accepted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class FlightReview(Base):
    __tablename__ = "flight_reviews"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('accepted', 'rejected')", name="ck_flight_review_decision"
        ),
    )

    flight_session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("flight_submissions.flight_session_id"), primary_key=True
    )
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    reviewed_by: Mapped[str] = mapped_column(String(100), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    reviewed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class LedgerEntry(Base):
    __tablename__ = "ledger_entries"
    __table_args__ = (
        CheckConstraint(
            "(recipient_kind = 'pilot' AND pilot_id IS NOT NULL AND company_id IS NULL) OR "
            "(recipient_kind = 'company' AND company_id IS NOT NULL AND pilot_id IS NULL)",
            name="ck_ledger_recipient",
        ),
        CheckConstraint("amount_minor_units > 0", name="ck_ledger_amount"),
        UniqueConstraint(
            "flight_session_id", "recipient_kind", name="uq_ledger_flight_recipient"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    flight_session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("flight_records.flight_session_id"), nullable=False
    )
    recipient_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    pilot_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("pilots.id"), index=True
    )
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("companies.id"), index=True
    )
    amount_minor_units: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
