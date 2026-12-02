# FlightCareer

FlightCareer is a planned self-hosted career platform for Microsoft Flight Simulator 2024. It treats the simulator as a flight engine and keeps career data—pilots, companies, aircraft, missions, finances, and flight records—outside the simulator's Career Mode.

## Status

The project is at the application-skeleton stage. The API, database, migrations, and web status page can be run with Docker Compose; career features are still planned. The MSFS 2024 SimConnect proof of concept has connected to a running simulator, streamed telemetry to a separate local API, and reconnected after restarting the client. Automatic reconnect after a simulator restart is implemented but not yet verified.

The current prototype reads aircraft identity, position, altitude, groundspeed, fuel, engine state, and on-ground state once per second. Its FastAPI receiver keeps sessions in memory and has no authentication; it listens on loopback for local development only. **Do not expose it to a network or treat it as a production service.**

## Quick start

Install Docker with the Compose plugin, copy `.env.example` to `.env`, and set a local database password. From the repository root:

```powershell
Copy-Item .env.example .env
# Edit POSTGRES_PASSWORD in .env before starting.
docker compose up --build --wait
```

Open `http://127.0.0.1:3000` for the web status page and `http://127.0.0.1:8000/docs` for the API documentation. The migration service runs Alembic before the API starts; the initial revision establishes migration history but creates no career tables yet. PostgreSQL data persists in the `postgres_data` volume. Use `docker compose down` to stop the stack without deleting data. Database initialization settings in `.env` apply only when the volume is first created.

The web and API ports bind to loopback. This is a development setup, not an internet-facing deployment; it has no authentication or HTTPS.

For simulator telemetry setup and its separate local receiver, see [`telemetry-poc/README.md`](telemetry-poc/README.md). The prototype is not yet integrated with the new API.

## Development checks

Backend (Python 3.13):

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
ruff check .
ruff format --check .
python -m pytest
```

Web (Node.js 22):

```powershell
cd web
npm ci
npm run lint
npm run format:check
npm run build
```

## Planned architecture

- **API:** FastAPI with PostgreSQL as the authoritative career database.
- **Web app:** React/Next.js using the API's OpenAPI contract.
- **Telemetry client:** Windows client using the official SimConnect managed SDK wrapper, kept separate from career-domain logic.
- **Deployment:** Docker Compose on a self-hosted Linux server; simulator clients run on Windows PCs.

The MVP starts with solo careers, companies, shared aircraft, passenger/cargo missions, and basic flight validation. Redis, object storage, multi-pilot missions, dynamic economy, Discord, AI, and X-Plane support are deferred.

## Project files

- [`design.md`](design.md) — original design draft.
- [`implementation-plan.md`](implementation-plan.md) — architecture decisions, milestones, and acceptance criteria.
- [`backend/`](backend/) and [`web/`](web/) — application skeleton.
- [`compose.yaml`](compose.yaml) — local services and migration startup.
- [`telemetry-poc/`](telemetry-poc/) — current SimConnect-to-API proof of concept.

