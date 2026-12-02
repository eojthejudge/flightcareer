import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints


def normalize_username(value):
    return value.strip().lower() if isinstance(value, str) else value


Username = Annotated[
    str,
    StringConstraints(pattern=r"^[a-z0-9_]{3,32}$"),
    BeforeValidator(normalize_username),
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
