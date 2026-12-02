import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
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


class AircraftCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    registration: Registration
    aircraft_type: Name
    airport_identifier: Identifier
    company_id: uuid.UUID | None = None


class AircraftResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    registration: str
    aircraft_type: str
    airport_identifier: str
    owner_user_id: uuid.UUID | None
    company_id: uuid.UUID | None
    status: Literal["available", "reserved", "in_flight", "maintenance"]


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


class MissionAcceptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    aircraft_id: uuid.UUID


class MissionAssignmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    mission_id: uuid.UUID
    pilot_id: uuid.UUID
    aircraft_id: uuid.UUID


class FlightSessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    assignment_id: uuid.UUID
    status: Literal["created", "in_progress", "submitted", "accepted", "rejected"]
    created_at: datetime
