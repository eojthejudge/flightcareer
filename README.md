# FlightCareer

FlightCareer is a planned self-hosted career platform for Microsoft Flight Simulator 2024. It treats the simulator as a flight engine and keeps career data—pilots, companies, aircraft, missions, finances, and flight records—outside the simulator's Career Mode.

## Status

The project is at the integration-proof stage. The MSFS 2024 SimConnect client has connected to a running simulator, streamed telemetry to the local API, and reconnected after restarting the client. Automatic reconnect after a simulator restart is implemented but not yet verified; the full career platform is still planned.

The current prototype reads aircraft identity, position, altitude, groundspeed, fuel, engine state, and on-ground state once per second. Its FastAPI receiver keeps sessions in memory and has no authentication; it listens on loopback for local development only. **Do not expose it to a network or treat it as a production service.**

## Quick start

See [`telemetry-poc/README.md`](telemetry-poc/README.md) for prerequisites and detailed commands. In brief:

1. Start the FastAPI receiver on `127.0.0.1:8000`.
2. Set `MSFS_SDK_PATH` to the root of your installed MSFS 2024 SDK.
3. Build and run the Windows .NET Framework 4.8 telemetry client while MSFS 2024 is running.

The API tests can be run from `telemetry-poc\api` with `python -m pytest`.

## Planned architecture

- **API:** FastAPI with PostgreSQL as the authoritative career database.
- **Web app:** React/Next.js using the API's OpenAPI contract.
- **Telemetry client:** Windows client using the official SimConnect managed SDK wrapper, kept separate from career-domain logic.
- **Deployment:** Docker Compose on a self-hosted Linux server; simulator clients run on Windows PCs.

The MVP starts with solo careers, companies, shared aircraft, passenger/cargo missions, and basic flight validation. Redis, object storage, multi-pilot missions, dynamic economy, Discord, AI, and X-Plane support are deferred.

## Project files

- [`design.md`](design.md) — original design draft.
- [`implementation-plan.md`](implementation-plan.md) — architecture decisions, milestones, and acceptance criteria.
- [`telemetry-poc/`](telemetry-poc/) — current SimConnect-to-API proof of concept.

