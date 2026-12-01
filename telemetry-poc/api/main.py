from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class TelemetrySample(BaseModel):
    model_config = ConfigDict(extra="forbid")

    timestamp: AwareDatetime
    aircraft_title: str = Field(min_length=1, max_length=256)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    altitude_feet: float
    groundspeed_knots: float = Field(ge=0)
    fuel_percent: float = Field(ge=0, le=100)
    engine_running: bool
    on_ground: bool


class CreateFlightSession(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pilot_id: str = Field(min_length=1, max_length=100)
    initial_telemetry: TelemetrySample


class FlightSession(BaseModel):
    session_id: UUID
    pilot_id: str
    created_at: datetime
    latest_telemetry: TelemetrySample
    sample_count: int = 1


app = FastAPI(title="FlightCareer Telemetry PoC", version="0.1.0")
sessions: dict[UUID, FlightSession] = {}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/flight-sessions", status_code=201, response_model=FlightSession)
def create_flight_session(request: CreateFlightSession) -> FlightSession:
    session = FlightSession(
        session_id=uuid4(),
        pilot_id=request.pilot_id,
        created_at=datetime.now(timezone.utc),
        latest_telemetry=request.initial_telemetry,
    )
    sessions[session.session_id] = session
    print(
        f"Started session {session.session_id} for {session.pilot_id}: "
        f"{session.latest_telemetry.aircraft_title}"
    )
    return session


@app.post(
    "/flight-sessions/{session_id}/telemetry",
    response_model=FlightSession,
)
def record_telemetry(session_id: UUID, sample: TelemetrySample) -> FlightSession:
    session = sessions.get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Flight session not found")

    updated = session.model_copy(
        update={
            "latest_telemetry": sample,
            "sample_count": session.sample_count + 1,
        }
    )
    sessions[session_id] = updated
    print(
        f"{session_id} sample {updated.sample_count}: "
        f"{sample.latitude:.5f}, {sample.longitude:.5f}, "
        f"{sample.altitude_feet:.0f} ft, {sample.groundspeed_knots:.1f} kt"
    )
    return updated
