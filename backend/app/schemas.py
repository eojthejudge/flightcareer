import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    AwareDatetime,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
    field_validator,
    model_validator,
)


def normalize_username(value):
    return value.strip().lower() if isinstance(value, str) else value


Username = Annotated[
    str,
    StringConstraints(pattern=r"^[a-z0-9_]{3,32}$"),
    BeforeValidator(normalize_username),
]
Identifier = Annotated[
    str,
    StringConstraints(pattern=r"^[A-Z0-9][A-Z0-9_-]{1,15}$"),
    BeforeValidator(
        lambda value: value.strip().upper() if isinstance(value, str) else value
    ),
]
Registration = Annotated[
    str,
    StringConstraints(pattern=r"^[A-Z0-9][A-Z0-9-]{0,31}$"),
    BeforeValidator(
        lambda value: value.strip().upper() if isinstance(value, str) else value
    ),
]
MissionReference = Annotated[
    str,
    StringConstraints(pattern=r"^[A-Z0-9][A-Z0-9_-]{0,63}$"),
    BeforeValidator(
        lambda value: value.strip().upper() if isinstance(value, str) else value
    ),
]
Currency = Annotated[
    str,
    StringConstraints(pattern=r"^[A-Z]{3}$"),
    BeforeValidator(
        lambda value: value.strip().upper() if isinstance(value, str) else value
    ),
]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]


class RegisterRequest(BaseModel):
    username: Username
    password: str = Field(min_length=12, max_length=256)


class LoginRequest(BaseModel):
    username: Username
    password: str = Field(min_length=1, max_length=256)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    username: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = 1800


class NameRequest(BaseModel):
    name: Name


class PilotResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str


class CompanyResponse(BaseModel):
    id: uuid.UUID
    name: str
    role: Literal["owner", "member"]


class AddMemberRequest(BaseModel):
    username: Username


class MemberResponse(BaseModel):
    id: uuid.UUID
    username: str
    role: Literal["owner", "member"]


class AirportCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    identifier: Identifier
    name: Name
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)


class AirportResponse(AirportCreate):
    model_config = ConfigDict(from_attributes=True)

    longest_runway_ft: int | None


class AircraftCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    registration: Registration
    aircraft_type: Name
    airport_identifier: Identifier
    company_id: uuid.UUID | None = None
    passenger_station_indexes: list[StrictInt] = Field(
        default_factory=list, max_length=100
    )
    cargo_station_indexes: list[StrictInt] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_station_indexes(self):
        validate_payload_station_indexes(
            self.passenger_station_indexes, self.cargo_station_indexes
        )
        return self


class AircraftResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    registration: str
    aircraft_type: str
    airport_identifier: str
    owner_user_id: uuid.UUID | None
    company_id: uuid.UUID | None
    passenger_station_indexes: list[int]
    cargo_station_indexes: list[int]
    passenger_capacity: int | None
    cargo_capacity_kg: Decimal | None
    minimum_runway_ft: int | None
    range_nm: int | None
    status: Literal["available", "reserved", "in_flight", "maintenance"]


class AircraftPerformanceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    passenger_capacity: StrictInt = Field(ge=0, le=10000)
    cargo_capacity_kg: Decimal = Field(
        ge=0, max_digits=10, decimal_places=2, allow_inf_nan=False
    )
    minimum_runway_ft: StrictInt = Field(gt=0, le=100000)
    range_nm: StrictInt = Field(gt=0, le=100000)


class AircraftPayloadStationsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    passenger_station_indexes: list[StrictInt] = Field(
        default_factory=list, max_length=100
    )
    cargo_station_indexes: list[StrictInt] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_station_indexes(self):
        validate_payload_station_indexes(
            self.passenger_station_indexes, self.cargo_station_indexes
        )
        return self


def validate_payload_station_indexes(
    passenger_station_indexes: list[int], cargo_station_indexes: list[int]
) -> None:
    indexes = passenger_station_indexes + cargo_station_indexes
    if any(index < 1 or index > 100 for index in indexes):
        raise ValueError("Payload station indexes must be between 1 and 100")
    if len(set(indexes)) != len(indexes):
        raise ValueError("Payload station indexes must be unique and non-overlapping")


class MissionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reference: MissionReference
    title: Name
    kind: Literal["passenger", "cargo"]
    departure_airport: Identifier
    arrival_airport: Identifier
    reward_minor_units: int = Field(gt=0, le=9_223_372_036_854_775_807)
    currency: Currency
    passenger_count: int | None = Field(default=None, gt=0, le=2_147_483_647)
    cargo_kg: Decimal | None = Field(
        default=None, gt=0, max_digits=10, decimal_places=2, allow_inf_nan=False
    )

    @model_validator(mode="after")
    def validate_route_and_payload(self):
        if self.departure_airport == self.arrival_airport:
            raise ValueError("Departure and arrival airports must differ")
        if self.kind == "passenger" and (
            self.passenger_count is None or self.cargo_kg is not None
        ):
            raise ValueError("Passenger missions require only passenger_count")
        if self.kind == "cargo" and (
            self.cargo_kg is None or self.passenger_count is not None
        ):
            raise ValueError("Cargo missions require only cargo_kg")
        return self


class MissionResponse(MissionCreate):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    generated: bool


class MissionAcceptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    aircraft_id: uuid.UUID


class MissionAssignmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    mission_id: uuid.UUID
    pilot_id: uuid.UUID
    aircraft_id: uuid.UUID


class AssignmentOverviewResponse(MissionAssignmentResponse):
    mission_reference: str
    title: str
    kind: Literal["passenger", "cargo"]
    departure_airport: str
    arrival_airport: str
    reward_minor_units: int
    currency: str
    aircraft_registration: str
    flight_session_id: uuid.UUID | None
    flight_status: (
        Literal["created", "in_progress", "submitted", "accepted", "rejected"] | None
    )


class FlightSessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    assignment_id: uuid.UUID
    status: Literal["created", "in_progress", "submitted", "accepted", "rejected"]
    created_at: datetime


class FlightPreflightConfigResponse(BaseModel):
    flight_session_id: uuid.UUID
    aircraft_registration: str
    passenger_station_indexes: list[int]
    cargo_station_indexes: list[int]
    mission_kind: Literal["passenger", "cargo"]
    passenger_count: int | None
    cargo_kg: Decimal | None


class PayloadStationReading(BaseModel):
    model_config = ConfigDict(extra="forbid")

    station_index: StrictInt = Field(ge=1, le=100)
    weight_kg: float = Field(ge=0, allow_inf_nan=False)


class TelemetrySample(BaseModel):
    model_config = ConfigDict(extra="forbid")

    timestamp: AwareDatetime
    aircraft_title: str = Field(min_length=1, max_length=256)
    aircraft_registration: Registration | None = None
    payload_stations: list[PayloadStationReading] = Field(
        default_factory=list, max_length=100
    )
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    altitude_feet: float = Field(allow_inf_nan=False)
    groundspeed_knots: float = Field(ge=0, allow_inf_nan=False)
    fuel_percent: float = Field(ge=0, le=100, allow_inf_nan=False)
    engine_running: StrictBool
    on_ground: StrictBool

    @field_validator("timestamp")
    @classmethod
    def normalize_timestamp(cls, value: datetime) -> datetime:
        try:
            return value.astimezone(timezone.utc)
        except OverflowError as exc:
            raise ValueError("Timestamp cannot be represented in UTC") from exc


class TelemetryBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(strict=True, ge=1, le=1)
    samples: list[TelemetrySample] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_order(self):
        if any(
            a.timestamp >= b.timestamp for a, b in zip(self.samples, self.samples[1:])
        ):
            raise ValueError("Sample timestamps must be strictly increasing")
        return self


class TelemetryAnomaly(BaseModel):
    from_sample: TelemetrySample
    to_sample: TelemetrySample
    elapsed_seconds: float
    calculated_speed_knots: float


class TelemetrySummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    flight_session_id: uuid.UUID
    sample_count: int
    first_sample: TelemetrySample
    latest_sample: TelemetrySample
    gap_count: int
    jump_count: int
    first_gap: TelemetryAnomaly | None
    first_jump: TelemetryAnomaly | None
    airborne_seen: bool | None
    implausible_speed_seen: bool | None
    first_implausible_speed: TelemetrySample | None


class FlightSubmissionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    flight_session_id: uuid.UUID
    submitted_at: datetime
    departure_distance_nm: float
    arrival_distance_nm: float
    review_reasons: list[str]


class FlightRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    flight_session_id: uuid.UUID
    accepted_at: datetime


class FlightReviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    flight_session_id: uuid.UUID
    decision: Literal["accepted", "rejected"]
    reviewed_by: str
    reason: str
    reviewed_at: datetime


class LedgerEntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    flight_session_id: uuid.UUID
    recipient_kind: Literal["pilot", "company"]
    pilot_id: uuid.UUID | None
    company_id: uuid.UUID | None
    amount_minor_units: int
    currency: str
    created_at: datetime


class BalanceResponse(BaseModel):
    currency: str
    amount_minor_units: int
