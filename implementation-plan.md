# Implementation Plan

## Objective

Build a self-hosted career platform for MSFS 2024 that works independently of the simulator's Career Mode. The simulator is the flight engine; the platform owns pilots, companies, aircraft, missions, finances, and flight records. Keep the first release small enough for a solo project, while leaving simulator integrations and multiplayer features replaceable.

## Initial technical decisions

- **Backend:** Python 3, FastAPI, SQLAlchemy, Alembic, and PostgreSQL.
- **Web app:** React with Next.js, using the backend's OpenAPI contract.
- **Simulator client:** Windows .NET Framework 4.8 desktop client using the official MSFS SDK managed SimConnect wrapper, isolated behind an adapter so a later X-Plane integration does not affect the API or career rules. Revisit modern .NET after the integration proof; the official managed-client guide currently documents .NET Framework 4.7 or later.
- **Deployment:** Docker Compose for the Linux-hosted API, web app, and PostgreSQL. The telemetry client runs on each player's Windows PC.
- **MVP transport/storage:** Authenticated HTTPS REST and PostgreSQL. Do not add Redis, MinIO, or real-time sockets until a feature needs them.
- **MVP boundaries:** One pilot can fly alone or belong to a company; companies can share aircraft. Implement passenger/cargo missions and basic flight validation. Defer shared multi-pilot missions, dynamic economy, Discord, AI, and X-Plane.

## Milestones

### 0. Validate the integration path

Before building the career system, prove that a Windows client can connect to MSFS 2024 through the supported SimConnect SDK and read aircraft identity, position, altitude, groundspeed, fuel, engine state, and on-ground state.

**Deliverable:** Small .NET proof-of-concept that logs those values and sends a sample flight-session request to a local FastAPI endpoint.

**Acceptance:** It connects to a running simulator, reports changing telemetry, reconnects after a simulator/client restart, and never requires access to Career Mode data. Record the SDK/package choice and setup steps in the repository.

### 1. Establish the deployable application skeleton

Create `backend/`, `web/`, `telemetry-client/`, and `infra/` areas. Add local development configuration, Dockerfiles, Docker Compose, environment-variable examples without secrets, health checks, and CI for formatting, linting, and tests. Add FastAPI health and OpenAPI endpoints and a minimal Next.js page that calls the API.

**Acceptance:** A clean checkout can start the API, web app, and PostgreSQL using the documented command; health checks pass; migrations can be applied to an empty database.

### 2. Implement identity and career data

Add database models and migrations for:

- Users and pilots (a user may manage a pilot).
- Companies, company memberships/roles, and company bank balance.
- Airports and aircraft, including registration, type, current airport, owner, and availability.
- Missions, assignments, and flight records.

Implement registration/login and authenticated API access using a standard password-hashing library and short-lived access tokens. Enforce authorization in the API: personal data is private, company assets are visible to members, and only permitted roles can manage company membership or assets. Keep finance changes in explicit ledger entries rather than silently editing balances.

**Acceptance:** API tests cover registration/login, unauthorized access, company membership boundaries, and creating/listing a pilot, company, aircraft, and mission. Database migrations upgrade a fresh database and preserve existing data in a migration test.

### 3. Deliver the first playable career loop

Implement the loop end to end:

1. A pilot views available missions and accepts one.
2. The system checks aircraft ownership/permission, availability, and that the aircraft is at the mission's departure airport.
3. The pilot starts a flight from the telemetry client; the API creates a flight session tied to the pilot, aircraft, and accepted mission.
4. The client uploads timestamped telemetry batches over authenticated HTTPS.
5. The backend validates session ownership, plausible state transitions, and mission departure/arrival; suspicious gaps or jumps are flagged for review rather than silently accepted or automatically punished.
6. On landing and arrival, the pilot submits the flight for completion. The backend records the flight and posts the configured reward and expenses to the finance ledger exactly once.

Use an explicit flight state machine (`created`, `in_progress`, `submitted`, `accepted`, `rejected`) and make start, submit, and payout operations idempotent. Persist enough telemetry summaries to audit a flight; do not retain high-frequency raw data indefinitely by default.

**Acceptance:** Integration tests prove a valid mission can be accepted and completed once; invalid aircraft location, wrong pilot/session, duplicate submissions, and impossible telemetry transitions cannot produce a payout. The web app can complete the same flow without direct database access.

### 4. Add modest mission and airport data

Build an airport import command using an initial, locally stored airport dataset (evaluate OurAirports and its license/attribution requirements before bundling or distributing data). Normalize airport identifiers, coordinates, and runway lengths. Add a deterministic mission generator for passenger and cargo offers based on airport pairs, distance, runway suitability, and simple configurable demand/reward rules.

**Acceptance:** Import is repeatable without duplicate airports; invalid rows are reported; generated missions use valid airports and aircraft/runway constraints; reward calculations are covered by unit tests. Keep the generator behind a service boundary so mod-provided generators can be added later.

### 5. Add shared-company fleet operations and first deployment

Finish company fleet screens and rules for aircraft availability/location, membership roles, and shared ownership. Add backup/restore guidance, database migration/deployment instructions, and an example reverse-proxy configuration. Test installation on a clean Linux host and document that simulator clients require Windows access to MSFS/SimConnect.

**Acceptance:** Two company members see the same fleet and mission state; concurrent attempts to reserve the same aircraft cannot both succeed; a fresh deployment can be restored from a database backup.

## Cross-cutting requirements

- Keep all career state authoritative in PostgreSQL; the client supplies observations, not trusted balances or completion decisions.
- Version the telemetry/API contract and reject malformed or out-of-order batches with actionable errors.
- Store secrets only in deployment environment configuration; provide safe example values and rotateable credentials.
- Add structured logs and request/session identifiers, but never log passwords or access tokens.
- Use migrations for schema changes and test domain rules independently of HTTP handlers.
- Keep simulator-specific code out of career-domain logic.

## Release gate

Call the MVP complete when a self-hosted Linux deployment can register two users, form a company, share an aircraft, offer and accept a mission, receive a real MSFS 2024 telemetry session from a Windows client, record a reviewable flight, and apply its reward once. X-Plane, multi-pilot missions, ongoing economy simulation, maintenance wear, live maps, Discord, and AI remain follow-up milestones.
