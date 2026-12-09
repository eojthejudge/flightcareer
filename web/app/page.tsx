import { cookies } from "next/headers";
import Image from "next/image";
import logo from "../public/logo.png";
import {
  acceptMission,
  createAircraft,
  createPilot,
  configureAircraftPayload,
  configureAircraftPerformance,
  registerAndLogin,
  signIn,
  signOut,
  startFlight,
  submitFlight,
} from "./actions";
import { apiIsHealthy } from "../lib/health";

export const dynamic = "force-dynamic";

type Pilot = { id: string; name: string };
type Airport = { identifier: string; name: string };
type Aircraft = {
  id: string;
  registration: string;
  aircraft_type: string;
  airport_identifier: string;
  status: string;
  passenger_station_indexes: number[];
  cargo_station_indexes: number[];
  passenger_capacity: number | null;
  cargo_capacity_kg: string | null;
  minimum_runway_ft: number | null;
  range_nm: number | null;
};
type Mission = {
  id: string;
  reference: string;
  title: string;
  kind: "passenger" | "cargo";
  departure_airport: string;
  arrival_airport: string;
  reward_minor_units: number;
  currency: string;
  passenger_count: number | null;
  cargo_kg: string | null;
};
type Assignment = {
  id: string;
  mission_id: string;
  aircraft_id: string;
  mission_reference: string;
  title: string;
  kind: "passenger" | "cargo";
  departure_airport: string;
  arrival_airport: string;
  reward_minor_units: number;
  currency: string;
  aircraft_registration: string;
  flight_session_id: string | null;
  flight_status: string | null;
};
type TelemetrySummary = {
  sample_count: number;
  latest_sample: {
    timestamp: string;
    on_ground: boolean;
  };
};
type FlightRecord = { flight_session_id: string };
type Balance = { currency: string; amount_minor_units: number };
type SearchParams = {
  error?: string;
  notice?: string;
};

async function apiGet<T>(path: string, token: string): Promise<T> {
  const baseUrl = process.env.API_BASE_URL;
  if (!baseUrl) {
    throw new Error("API_BASE_URL is not configured");
  }
  const response = await fetch(new URL(path, baseUrl), {
    headers: { Authorization: `Bearer ${token}` },
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`API request ${path} failed (${response.status})`);
  }
  return response.json() as Promise<T>;
}

async function apiGetOptional<T>(
  path: string,
  token: string,
): Promise<T | null> {
  const baseUrl = process.env.API_BASE_URL;
  if (!baseUrl) {
    throw new Error("API_BASE_URL is not configured");
  }
  const response = await fetch(new URL(path, baseUrl), {
    headers: { Authorization: `Bearer ${token}` },
    cache: "no-store",
  });
  if (response.status === 404) {
    return null;
  }
  if (!response.ok) {
    throw new Error(`API request ${path} failed (${response.status})`);
  }
  return response.json() as Promise<T>;
}

function formatMoney(amount: number, currency: string): string {
  return `${currency} ${(amount / 100).toFixed(2)}`;
}

export default async function Home({
  searchParams,
}: {
  searchParams: Promise<SearchParams>;
}) {
  const healthy = await apiIsHealthy();
  const params = await searchParams;
  const token = (await cookies()).get("flightcareer_access_token")?.value;

  return (
    <main className="shell">
      <header className="masthead">
        <div className="brand">
          <Image
            src={logo}
            alt=""
            width={128}
            height={128}
            priority
            className="brand-logo"
          />
          <div>
            <p className="eyebrow">YOUR OWN CAREER, YOUR OWN SKIES</p>
            <h1>FlightCareer</h1>
            <p className="intro">
              Build your fleet, fly the contract, and track every reward.
            </p>
          </div>
        </div>
        <p
          className={`api-status ${healthy ? "online" : "offline"}`}
          role="status"
        >
          <span aria-hidden="true" />
          API {healthy ? "online" : "offline"}
        </p>
      </header>

      {params.error && (
        <p className="notice error" role="alert">
          {params.error}
        </p>
      )}
      {params.notice && (
        <p className="notice success" role="status">
          {params.notice}
        </p>
      )}

      {!token ? (
        <section className="auth-grid">
          <article className="panel">
            <p className="eyebrow">RETURNING PILOT</p>
            <h2>Sign in</h2>
            <form action={signIn} className="form-stack">
              <label>
                Username
                <input name="username" autoComplete="username" required />
              </label>
              <label>
                Password
                <input
                  name="password"
                  type="password"
                  autoComplete="current-password"
                  required
                />
              </label>
              <button type="submit">Sign in</button>
            </form>
          </article>
          <article className="panel">
            <p className="eyebrow">NEW TO FLIGHTCAREER</p>
            <h2>Create account</h2>
            <form action={registerAndLogin} className="form-stack">
              <label>
                Username
                <input
                  name="username"
                  autoComplete="username"
                  minLength={3}
                  maxLength={32}
                  required
                />
              </label>
              <label>
                Password
                <input
                  name="password"
                  type="password"
                  autoComplete="new-password"
                  minLength={12}
                  maxLength={256}
                  required
                />
              </label>
              <button type="submit">Create account</button>
            </form>
          </article>
        </section>
      ) : (
        <CareerDashboard token={token} />
      )}
    </main>
  );
}

async function CareerDashboard({ token }: { token: string }) {
  const [pilots, airports, aircraft, missions, assignments, records, balances] =
    await Promise.all([
      apiGet<Pilot[]>("/pilots", token),
      apiGet<Airport[]>("/airports", token),
      apiGet<Aircraft[]>("/aircraft", token),
      apiGet<Mission[]>("/missions", token),
      apiGet<Assignment[]>("/assignments", token),
      apiGet<FlightRecord[]>("/flight-records", token),
      apiGet<Balance[]>("/balances", token),
    ]);
  const pilot = pilots[0];
  const activeAssignments = assignments.filter(
    (assignment) =>
      assignment.flight_status !== "accepted" &&
      assignment.flight_status !== "rejected",
  );
  const telemetrySummaries = await Promise.all(
    activeAssignments.map(async (assignment) => {
      if (!assignment.flight_session_id) {
        return null;
      }
      return apiGetOptional<TelemetrySummary>(
        `/flight-sessions/${encodeURIComponent(assignment.flight_session_id)}/telemetry`,
        token,
      );
    }),
  );
  const assignmentTelemetry = new Map(
    activeAssignments.map((assignment, index) => [
      assignment.id,
      telemetrySummaries[index],
    ]),
  );

  return (
    <>
      <section className="dashboard-bar">
        <div>
          <p className="eyebrow">CAREER DASHBOARD</p>
          <h2>{pilot ? `Welcome, ${pilot.name}` : "Set up your pilot"}</h2>
        </div>
        <form action={signOut}>
          <button className="button-secondary" type="submit">
            Sign out
          </button>
        </form>
      </section>

      {!pilot ? (
        <section className="panel narrow">
          <p className="eyebrow">FIRST THINGS FIRST</p>
          <h2>Create your pilot</h2>
          <form action={createPilot} className="form-stack">
            <label>
              Pilot name
              <input name="name" maxLength={100} required />
            </label>
            <button type="submit">Create pilot</button>
          </form>
        </section>
      ) : (
        <>
          <section className="overview-grid">
            <article className="stat-card">
              <span className="stat-label">Available contracts</span>
              <strong>{missions.length}</strong>
            </article>
            <article className="stat-card">
              <span className="stat-label">Aircraft in fleet</span>
              <strong>{aircraft.length}</strong>
            </article>
            <article className="stat-card">
              <span className="stat-label">Completed flights</span>
              <strong>{records.length}</strong>
            </article>
            <article className="stat-card">
              <span className="stat-label">Career balance</span>
              <strong className="balance">
                {balances.length
                  ? balances
                      .map((item) =>
                        formatMoney(item.amount_minor_units, item.currency),
                      )
                      .join(" · ")
                  : "—"}
              </strong>
            </article>
          </section>

          <section className="content-grid">
            <div className="main-column">
              <section className="section">
                <div className="section-heading">
                  <div>
                    <p className="eyebrow">YOUR ACTIVE WORK</p>
                    <h2>Current assignments</h2>
                  </div>
                  <span className="count">
                    {activeAssignments.length} active
                  </span>
                </div>
                {activeAssignments.length === 0 ? (
                  <p className="empty-state">
                    Accept a contract to see it here.
                  </p>
                ) : (
                  <div className="assignment-list">
                    {activeAssignments.map((assignment) => {
                      const telemetry = assignmentTelemetry.get(assignment.id);
                      return (
                        <article
                          className="assignment-card"
                          key={assignment.id}
                        >
                          <div>
                            <span className="eyebrow">
                              {assignment.mission_reference}
                            </span>
                            <h3>{assignment.title}</h3>
                            <p className="route">
                              {assignment.departure_airport} →{" "}
                              {assignment.arrival_airport}
                            </p>
                            <p className="hint">
                              {assignment.aircraft_registration} ·{" "}
                              {formatMoney(
                                assignment.reward_minor_units,
                                assignment.currency,
                              )}
                            </p>
                            {assignment.flight_session_id && (
                              <p className="hint">
                                Session {assignment.flight_session_id} ·{" "}
                                {assignment.flight_status?.replace("_", " ")}
                              </p>
                            )}
                            {assignment.flight_session_id &&
                              assignment.flight_status === "in_progress" &&
                              (telemetry ? (
                                <p className="hint">
                                  {telemetry.sample_count} telemetry samples ·
                                  latest{" "}
                                  {new Date(
                                    telemetry.latest_sample.timestamp,
                                  ).toLocaleString()}{" "}
                                  ·{" "}
                                  {telemetry.latest_sample.on_ground
                                    ? "on ground"
                                    : "airborne"}
                                </p>
                              ) : (
                                <p className="hint">
                                  No telemetry has been received yet.
                                </p>
                              ))}
                            {assignment.flight_status === "submitted" && (
                              <p className="hint">
                                Submitted and awaiting operator review.
                              </p>
                            )}
                          </div>
                          <div className="assignment-actions">
                            {assignment.flight_status !== "submitted" && (
                              <form action={startFlight}>
                                <input
                                  type="hidden"
                                  name="assignment_id"
                                  value={assignment.id}
                                />
                                <button type="submit">
                                  {assignment.flight_session_id
                                    ? "Resume flight session"
                                    : "Prepare flight session"}
                                </button>
                              </form>
                            )}
                            {assignment.flight_session_id &&
                              assignment.flight_status === "in_progress" && (
                                <form action={submitFlight}>
                                  <input
                                    type="hidden"
                                    name="flight_id"
                                    value={assignment.flight_session_id}
                                  />
                                  <button
                                    className="button-secondary"
                                    type="submit"
                                  >
                                    Submit flight
                                  </button>
                                </form>
                              )}
                          </div>
                        </article>
                      );
                    })}
                  </div>
                )}
              </section>

              <section className="section">
                <div className="section-heading">
                  <div>
                    <p className="eyebrow">PICK YOUR NEXT FLIGHT</p>
                    <h2>Available contracts</h2>
                  </div>
                  <span className="count">{missions.length} open</span>
                </div>
                {missions.length === 0 ? (
                  <p className="empty-state">
                    No open contracts yet. Check back after an operator adds
                    missions.
                  </p>
                ) : (
                  <div className="mission-list">
                    {missions.map((mission) => {
                      const compatibleAircraft = aircraft.filter(
                        (item) =>
                          item.status === "available" &&
                          item.airport_identifier === mission.departure_airport,
                      );
                      return (
                        <article className="mission-card" key={mission.id}>
                          <div className="mission-topline">
                            <span className="mission-kind">{mission.kind}</span>
                            <span className="mission-ref">
                              {mission.reference}
                            </span>
                          </div>
                          <h3>{mission.title}</h3>
                          <p className="route">
                            {mission.departure_airport}
                            <span aria-hidden="true"> → </span>
                            {mission.arrival_airport}
                          </p>
                          <div className="mission-details">
                            <span>
                              {mission.kind === "passenger"
                                ? `${mission.passenger_count} passengers`
                                : `${mission.cargo_kg} kg cargo`}
                            </span>
                            <strong>
                              {formatMoney(
                                mission.reward_minor_units,
                                mission.currency,
                              )}
                            </strong>
                          </div>
                          {compatibleAircraft.length ? (
                            <form
                              action={acceptMission}
                              className="accept-form"
                            >
                              <input
                                type="hidden"
                                name="mission_id"
                                value={mission.id}
                              />
                              <label>
                                Aircraft
                                <select name="aircraft_id" required>
                                  {compatibleAircraft.map((item) => (
                                    <option key={item.id} value={item.id}>
                                      {item.registration} · {item.aircraft_type}
                                    </option>
                                  ))}
                                </select>
                              </label>
                              <button type="submit">Accept contract</button>
                            </form>
                          ) : (
                            <p className="hint">
                              Add an available aircraft at{" "}
                              {mission.departure_airport} to accept this
                              contract.
                            </p>
                          )}
                        </article>
                      );
                    })}
                  </div>
                )}
              </section>
            </div>

            <aside className="side-column">
              <section className="panel">
                <p className="eyebrow">GROW YOUR FLEET</p>
                <h2>Add aircraft</h2>
                {airports.length === 0 ? (
                  <p className="empty-state">
                    The airport catalog is empty. Ask an operator to add
                    airports before registering aircraft.
                  </p>
                ) : (
                  <form action={createAircraft} className="form-stack">
                    <p className="hint">
                      Configure 1-based MSFS payload station numbers. Passenger
                      stations should be seats excluding pilot and crew; list
                      cargo holds separately.
                    </p>
                    <label>
                      Registration
                      <input
                        name="registration"
                        maxLength={32}
                        placeholder="N123FC"
                        required
                      />
                    </label>
                    <label>
                      Aircraft type
                      <input
                        name="aircraft_type"
                        maxLength={100}
                        placeholder="Cessna 172"
                        required
                      />
                    </label>
                    <label>
                      Current airport
                      <select name="airport_identifier" required>
                        {airports.map((airport) => (
                          <option
                            key={airport.identifier}
                            value={airport.identifier}
                          >
                            {airport.identifier} · {airport.name}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>
                      Passenger seat stations
                      <input
                        name="passenger_station_indexes"
                        inputMode="numeric"
                        placeholder="1, 2, 3, 4"
                      />
                    </label>
                    <label>
                      Cargo stations
                      <input
                        name="cargo_station_indexes"
                        inputMode="numeric"
                        placeholder="5, 6"
                      />
                    </label>
                    <button type="submit">Add aircraft</button>
                  </form>
                )}
              </section>
              <section className="panel fleet-panel">
                <p className="eyebrow">FLEET STATUS</p>
                <h2>Your aircraft</h2>
                <p className="hint">
                  Payload mappings can be edited before an aircraft starts its
                  flight, including while it is reserved.
                </p>
                {aircraft.length === 0 ? (
                  <p className="empty-state">No aircraft in your fleet yet.</p>
                ) : (
                  <ul className="fleet-list">
                    {aircraft.map((item) => (
                      <li key={item.id}>
                        <span>
                          <strong>{item.registration}</strong>
                          <small>{item.aircraft_type}</small>
                        </span>
                        <span className="fleet-location">
                          <strong>{item.airport_identifier}</strong>
                          <small>{item.status.replace("_", " ")}</small>
                        </span>
                        <form
                          action={configureAircraftPayload}
                          className="payload-config-form"
                        >
                          <input
                            type="hidden"
                            name="aircraft_id"
                            value={item.id}
                          />
                          <label>
                            Passenger seat stations
                            <input
                              name="passenger_station_indexes"
                              defaultValue={item.passenger_station_indexes.join(
                                ", ",
                              )}
                              placeholder="1, 2, 3, 4"
                              disabled={
                                !["available", "reserved"].includes(item.status)
                              }
                            />
                          </label>
                          <label>
                            Cargo stations
                            <input
                              name="cargo_station_indexes"
                              defaultValue={item.cargo_station_indexes.join(
                                ", ",
                              )}
                              placeholder="5, 6"
                              disabled={
                                !["available", "reserved"].includes(item.status)
                              }
                            />
                          </label>
                          <button
                            className="button-secondary"
                            type="submit"
                            disabled={
                              !["available", "reserved"].includes(item.status)
                            }
                          >
                            Save payload mapping
                          </button>
                        </form>
                        <form
                          action={configureAircraftPerformance}
                          className="payload-config-form"
                        >
                          <input
                            type="hidden"
                            name="aircraft_id"
                            value={item.id}
                          />
                          <label>
                            Passenger capacity (excluding crew)
                            <input
                              name="passenger_capacity"
                              type="number"
                              min="0"
                              max="10000"
                              required
                              defaultValue={item.passenger_capacity ?? ""}
                              disabled={item.status !== "available"}
                            />
                          </label>
                          <label>
                            Cargo capacity (kg)
                            <input
                              name="cargo_capacity_kg"
                              type="number"
                              min="0"
                              step="0.01"
                              required
                              defaultValue={item.cargo_capacity_kg ?? ""}
                              disabled={item.status !== "available"}
                            />
                          </label>
                          <label>
                            Minimum runway (ft)
                            <input
                              name="minimum_runway_ft"
                              type="number"
                              min="1"
                              max="100000"
                              required
                              defaultValue={item.minimum_runway_ft ?? ""}
                              disabled={item.status !== "available"}
                            />
                          </label>
                          <label>
                            Range (nautical miles)
                            <input
                              name="range_nm"
                              type="number"
                              min="1"
                              max="100000"
                              required
                              defaultValue={item.range_nm ?? ""}
                              disabled={item.status !== "available"}
                            />
                          </label>
                          <button
                            className="button-secondary"
                            type="submit"
                            disabled={item.status !== "available"}
                          >
                            Save performance profile
                          </button>
                        </form>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </aside>
          </section>
          <p className="footnote">
            Flight sessions and submission are managed here. Telemetry capture
            uses the separate SimConnect client; flagged flights still require
            operator review.
          </p>
        </>
      )}
    </>
  );
}
