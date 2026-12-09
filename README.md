# FlightCareer

FlightCareer is a planned self-hosted career platform for Microsoft Flight Simulator 2020 and 2024. It treats the simulator as a flight engine and keeps career data—pilots, companies, aircraft, missions, finances, and flight records—outside the simulator's Career Mode.

## Status

The API supports account registration and login, pilots, companies, aircraft, mission offers, flight sessions, telemetry, and automatic settlement of unflagged flights. Flagged flights await review. The Windows SimConnect client now signs in to the career API and streams telemetry to a flight session created from the dashboard. One MSFS 2020 flight has worked; broader compatibility and reconnect behavior need verification. End-to-end testing against MSFS 2024, including reconnect after a simulator restart, remains to be verified.

The client reads aircraft identity, position, altitude, groundspeed, fuel, engine state, and on-ground state once per second. The local Compose stack is intended for development and binds its web and API ports to loopback; **do not expose it to a network or treat it as a production service.**

## Quick start

Install Docker with the Compose plugin, copy `.env.example` to `.env`, and set a local database password and a unique random signing key. From the repository root:

```powershell
Copy-Item .env.example .env
# Generate a key with: python -c "import secrets; print(secrets.token_urlsafe(32))"
# Edit POSTGRES_PASSWORD and AUTH_SECRET_KEY in .env before starting.
docker compose up --build --wait
```

Open `http://127.0.0.1:3000` for the web career dashboard and `http://127.0.0.1:8000/docs` for the API documentation. The migration service runs Alembic before the API starts. PostgreSQL data persists in the `postgres_data` volume. Use `docker compose down` to stop the stack without deleting data. Database initialization settings in `.env` apply only when the volume is first created. Compose configures the web server to reach the API at `http://api:8000`; when running Next.js directly, set `API_BASE_URL` to the API's reachable URL (for example `http://127.0.0.1:8000`).

The web and API ports bind to loopback. This is a development setup, not an internet-facing deployment: it has no HTTPS or login rate limiting. Registration is open to anyone who can reach the API. Changing `AUTH_SECRET_KEY` invalidates existing access tokens.

For private Linux deployment, HTTPS tunneling, backups, and recovery, see [`deployment.md`](deployment.md).

Register or sign in from the dashboard. It stores the short-lived API token in an HTTP-only cookie and provides pilot setup, personal aircraft creation, available contracts, acceptance, flight-session creation, flight records, and pilot balances. Company creators are owners and may add existing users; ordinary members can view membership but cannot manage it.

The airport catalog starts empty. After starting Compose, an operator can add an airport:

```powershell
docker compose run --rm --no-deps api python -m app.airports LSZB "Bern Airport" 46.9141 7.4972
```

Authenticated users can list `/airports` and create or list `/aircraft`. Aircraft are personal by default; providing a `company_id` creates a company aircraft and requires the company owner role. Company members can view and reserve shared aircraft but cannot create them. Aircraft records start as available; purchases and relocation are not implemented. Configure each aircraft's passenger-seat and cargo-hold station indexes in the dashboard while it is available or reserved, before the flight starts. Use 1-based MSFS payload station numbers; passenger mappings should omit the pilot and crew stations.

To import the bundled Swiss [OurAirports](https://ourairports.com/data/) public-domain snapshot:

```powershell
docker compose up --build --wait
docker compose run --rm --no-deps api python -m app.airport_import
```

The import updates the name, coordinates, and longest open runway for matching identifiers, including manually added airports. It leaves airports absent from the snapshot alone. Review and back up your data before importing: changing coordinates affects preflight and arrival checks. Repeating the import does not duplicate airports. Invalid rows are reported to stderr and valid rows are committed; the command exits nonzero if any rows were invalid. Supply `--airports` and `--runways` paths to import other OurAirports CSV files available inside the container. See `backend\data\ourairports\README.md` for snapshot provenance.

After adding both airports, an operator can create an offer:

```powershell
docker compose run --rm --no-deps api python -m app.missions CHARTER-001 "Bern to Lugano" passenger LSZB LSZA 135000 CHF --passengers 4
```

The amount is in the currency's minor units (135000 = CHF 1,350.00). Cargo offers use `cargo` and `--cargo-kg` instead of `--passengers`. References must be unique. All authenticated users can list available offers through `/missions`; creation is operator-only. A user with a pilot can accept an offer via `POST /missions/{mission_id}/accept` with `{"aircraft_id": "..."}`. The aircraft must be available, at the departure airport, and personally owned or owned by a company the user belongs to. The operation reserves the aircraft and removes the offer from the available list; users can see their own assignments at `/assignments`. Cancellation is not yet implemented.

To generate offers, first configure an available aircraft's passenger and cargo capacities, minimum runway length in feet, and range in nautical miles on the dashboard. These are operator-entered estimates, not certified aircraft performance data. Then, for example:

```powershell
docker compose run --rm --no-deps api python -m app.mission_generator N123FC cargo --cargo-kg 100 --currency CHF --base-reward 10000 --reward-per-nm 500 --limit 10
```

This creates up to 10 offers from that aircraft's recorded airport, ordered by destination identifier. Use `passenger --passengers 2` instead of `cargo --cargo-kg 100` for passenger offers. The fixed payload is the demand input; reward is the base amount plus the great-circle distance in nautical miles times the per-mile rate, rounded to the nearest minor currency unit. The same inputs produce the same references and rerunning skips existing offers. Generated offers require a complete aircraft profile and sufficient capacity, range, and known open-runway length at both ends; these checks run again when accepting an offer. Manual offers retain their existing behavior. Runway surfaces, obstacles, weather, fuel reserves, actual takeoff/landing performance, and airport availability in MSFS are not checked; verify them separately.

The Compose `mission-generator` service also runs automatically at startup and every 60 minutes. For every airport with a known runway, it randomly selects suitable destinations and aircraft profiles and replenishes up to three available passenger and three cargo offers per departure. Both manual and generated offers count toward the cap; at most one available offer per route and kind is generated. Accepted offers no longer count and may be replaced on the next pass. It considers all configured aircraft profiles, including aircraft located elsewhere or currently unavailable; an aircraft must still be available at the departure airport to accept an offer. Set payload station mappings before flying. Airports without runway data and aircraft without complete performance profiles cannot produce suitable offers.

Configure the worker in `.env` using `MISSION_OFFERS_PER_KIND` (1–100, default `3`), `MISSION_INTERVAL_MINUTES` (1–10080, default `60`), `MISSION_CURRENCY` (default `CHF`), `MISSION_BASE_REWARD` (default `10000` minor units), and `MISSION_REWARD_PER_NM` (default `500` minor units per NM). Random passenger counts and cargo weights are positive and within a selected aircraft's capacity. Review output with `docker compose logs mission-generator`; changes to settings take effect after recreating the service. Rewards and performance remain estimates, not real-world flight planning.

The assigned pilot can create a persistent flight session from the dashboard or via `POST /assignments/{assignment_id}/flight-session`, and retrieve it with `GET /flight-sessions/{flight_id}`. Retrying creation returns the same session. A new session is in `created` state and its aircraft remains reserved. The first telemetry sample starts the flight only if it is current (within 30 seconds), reports the assigned aircraft registration, shows the aircraft on the ground, and places it within 3 nautical miles of the departure airport. Invalid preflight samples are rejected without starting the session; the SimConnect client waits and retries with the next sample. The dashboard shows current assignments above open contracts, including telemetry progress and an action to submit an in-progress flight.

The assigned pilot can upload telemetry to `POST /flight-sessions/{flight_id}/telemetry` as `{"version": 1, "samples": [...]}` (1–100 samples; see `/docs` for fields). Timestamps must include a timezone and increase strictly within and across batches. The first accepted sample must report the configured payload station weights: passenger missions require the exact passenger count from occupied mapped seat stations; cargo missions require the mapped cargo weight within 1 kg of the offer. After preflight checks pass, the first accepted batch moves the session to `in_progress` and the aircraft to `in_flight`. Duplicate or older samples are rejected; after an uncertain upload, retrieve `GET /flight-sessions/{flight_id}/telemetry` and resume after its latest timestamp. Only the first and latest samples, counts, and the first example of each anomaly are retained, not the full telemetry stream. Gaps over 120 seconds and position changes implying over 1,500 knots are flagged for review, not rejected or punished.

The assigned pilot may submit with `POST /flight-sessions/{flight_id}/submit` once the latest sample is on the ground within 3 nautical miles of the arrival airport coordinates. The API records review reasons for missing or incomplete airborne evidence, gaps, jumps, and reported speeds above 1,500 knots (or 250 knots on the ground). Older telemetry summaries have incomplete speed history, so existing submissions and flights using those summaries require review. Submission is idempotent and stops further telemetry. Unflagged flights are accepted automatically: a flight record and reward ledger entries are created, and the aircraft becomes available at the arrival airport. The pilot receives the entire reward for personal aircraft; for company aircraft, the pilot receives 20% rounded down to whole minor units and the company receives the remainder. No expenses are charged yet. Flagged flights remain `submitted`, with their aircraft in flight and no payout until an operator reviews them.

Pilots can inspect `/flight-records`, `/ledger`, and `/balances`; company members can inspect `/companies/{company_id}/ledger` and `/companies/{company_id}/balances`. Balances are derived from ledger entries and grouped by currency. The checks are preliminary: they do not verify aircraft identity, and telemetry is client-supplied. Automatic settlement is therefore not tamper-proof; do not treat it as suitable for competitive or adversarial use.

The flight-ledger migration refuses to downgrade once flight records exist; restore a backup instead.

Operators can inspect pending submissions and retained evidence with `docker compose run --rm --no-deps api python -m app.reviews list` and `docker compose run --rm --no-deps api python -m app.reviews show <flight-id>`. Accept or reject a flagged flight with an audited operator identity and reason:

```powershell
docker compose run --rm --no-deps api python -m app.reviews decide <flight-id> accept --reviewer "Operator name" --reason "Evidence checked"
docker compose run --rm --no-deps api python -m app.reviews decide <flight-id> reject --reviewer "Operator name" --reason "Evidence does not support this flight"
```

Accepting settles the reward and releases the aircraft at the arrival airport. Rejecting pays nothing and also releases the aircraft there. A repeated identical decision is idempotent; a conflicting decision is refused. `list` accepts `--limit` and `--offset` for pagination. These commands require trusted deployment shell access; operator identities are audit labels, not authenticated accounts.

For SimConnect client setup and instructions for attaching it to a dashboard flight session, see [`telemetry-poc/README.md`](telemetry-poc/README.md).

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

Database integration tests require a **dedicated, migrated PostgreSQL test database**: set `POSTGRES_HOST`, `POSTGRES_DB`, `POSTGRES_USER`, and `POSTGRES_PASSWORD`, run `alembic upgrade head`, then set `TEST_DATABASE_URL` (a SQLAlchemy `postgresql+psycopg` URL) before running pytest. Without it, those tests are skipped. Never point tests at a production database.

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
- [`functionality-status.md`](functionality-status.md) — functionality examples and their current implementation status.
- [`backend/`](backend/) and [`web/`](web/) — application skeleton.
- [`compose.yaml`](compose.yaml) — local services and migration startup.
- [`telemetry-poc/`](telemetry-poc/) — current SimConnect-to-API proof of concept.

