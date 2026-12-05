"use server";

import { cookies, headers } from "next/headers";
import { redirect } from "next/navigation";

const SESSION_COOKIE = "flightcareer_access_token";

function apiUrl(path: string): URL {
  const baseUrl = process.env.API_BASE_URL;
  if (!baseUrl) {
    throw new Error("API_BASE_URL is not configured");
  }
  return new URL(path, baseUrl);
}

async function request(
  path: string,
  init: RequestInit = {},
  authenticated = true,
): Promise<Response> {
  const token = authenticated
    ? (await cookies()).get(SESSION_COOKIE)?.value
    : undefined;
  return fetch(apiUrl(path), {
    ...init,
    cache: "no-store",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...init.headers,
    },
  });
}

async function apiError(response: Response): Promise<string> {
  const body: unknown = await response.json();
  if (
    typeof body === "object" &&
    body !== null &&
    "detail" in body &&
    typeof body.detail === "string"
  ) {
    return body.detail;
  }
  return `Request failed (${response.status})`;
}

function redirectWith(key: "error" | "notice", message: string): never {
  redirect(`/?${key}=${encodeURIComponent(message)}`);
}

function formString(data: FormData, key: string): string {
  const value = data.get(key);
  return typeof value === "string" ? value : "";
}

function stationIndexes(data: FormData, key: string): number[] {
  const value = formString(data, key).trim();
  if (!value) {
    return [];
  }
  const parts = value.split(",").map((part) => part.trim());
  if (parts.some((part) => !/^\d+$/.test(part))) {
    redirectWith("error", "Payload stations must be comma-separated numbers.");
  }
  return parts.map(Number);
}

async function setSessionCookie(token: string): Promise<void> {
  const forwardedProtocol = (await headers()).get("x-forwarded-proto");
  (await cookies()).set(SESSION_COOKIE, token, {
    httpOnly: true,
    sameSite: "lax",
    secure: forwardedProtocol === "https",
    path: "/",
    maxAge: 1800,
  });
}

async function login(username: string, password: string): Promise<void> {
  const response = await request(
    "/auth/login",
    { method: "POST", body: JSON.stringify({ username, password }) },
    false,
  );
  if (!response.ok) {
    redirectWith("error", await apiError(response));
  }
  const body: unknown = await response.json();
  if (
    typeof body !== "object" ||
    body === null ||
    !("access_token" in body) ||
    typeof body.access_token !== "string"
  ) {
    throw new Error("The API returned an invalid login response");
  }
  await setSessionCookie(body.access_token);
}

export async function registerAndLogin(data: FormData): Promise<void> {
  const username = formString(data, "username");
  const password = formString(data, "password");
  const response = await request(
    "/auth/register",
    { method: "POST", body: JSON.stringify({ username, password }) },
    false,
  );
  if (!response.ok) {
    redirectWith("error", await apiError(response));
  }
  await login(username, password);
  redirectWith("notice", "Account created.");
}

export async function signIn(data: FormData): Promise<void> {
  await login(formString(data, "username"), formString(data, "password"));
  redirectWith("notice", "Signed in.");
}

export async function signOut(): Promise<void> {
  (await cookies()).delete(SESSION_COOKIE);
  redirect("/");
}

export async function createPilot(data: FormData): Promise<void> {
  const response = await request("/pilots", {
    method: "POST",
    body: JSON.stringify({ name: formString(data, "name") }),
  });
  if (!response.ok) {
    redirectWith("error", await apiError(response));
  }
  redirectWith("notice", "Pilot created.");
}

export async function createAircraft(data: FormData): Promise<void> {
  const response = await request("/aircraft", {
    method: "POST",
    body: JSON.stringify({
      registration: formString(data, "registration"),
      aircraft_type: formString(data, "aircraft_type"),
      airport_identifier: formString(data, "airport_identifier"),
      passenger_station_indexes: stationIndexes(
        data,
        "passenger_station_indexes",
      ),
      cargo_station_indexes: stationIndexes(data, "cargo_station_indexes"),
    }),
  });
  if (!response.ok) {
    redirectWith("error", await apiError(response));
  }
  redirectWith("notice", "Aircraft added to your fleet.");
}

export async function configureAircraftPayload(data: FormData): Promise<void> {
  const aircraftId = formString(data, "aircraft_id");
  const response = await request(
    `/aircraft/${encodeURIComponent(aircraftId)}/payload-stations`,
    {
      method: "PUT",
      body: JSON.stringify({
        passenger_station_indexes: stationIndexes(
          data,
          "passenger_station_indexes",
        ),
        cargo_station_indexes: stationIndexes(data, "cargo_station_indexes"),
      }),
    },
  );
  if (!response.ok) {
    redirectWith("error", await apiError(response));
  }
  redirectWith("notice", "Aircraft payload stations updated.");
}

export async function configureAircraftPerformance(
  data: FormData,
): Promise<void> {
  const aircraftId = formString(data, "aircraft_id");
  const response = await request(
    `/aircraft/${encodeURIComponent(aircraftId)}/performance`,
    {
      method: "PUT",
      body: JSON.stringify({
        passenger_capacity: Number(formString(data, "passenger_capacity")),
        cargo_capacity_kg: formString(data, "cargo_capacity_kg"),
        minimum_runway_ft: Number(formString(data, "minimum_runway_ft")),
        range_nm: Number(formString(data, "range_nm")),
      }),
    },
  );
  if (!response.ok) {
    redirectWith("error", await apiError(response));
  }
  redirectWith("notice", "Aircraft performance profile updated.");
}

export async function acceptMission(data: FormData): Promise<void> {
  const missionId = formString(data, "mission_id");
  const response = await request(
    `/missions/${encodeURIComponent(missionId)}/accept`,
    {
      method: "POST",
      body: JSON.stringify({ aircraft_id: formString(data, "aircraft_id") }),
    },
  );
  if (!response.ok) {
    redirectWith("error", await apiError(response));
  }
  redirectWith("notice", "Mission accepted; your aircraft is reserved.");
}

export async function startFlight(data: FormData): Promise<void> {
  const assignmentId = formString(data, "assignment_id");
  const response = await request(
    `/assignments/${encodeURIComponent(assignmentId)}/flight-session`,
    { method: "POST" },
  );
  if (!response.ok) {
    redirectWith("error", await apiError(response));
  }
  const body: unknown = await response.json();
  if (
    typeof body !== "object" ||
    body === null ||
    !("id" in body) ||
    typeof body.id !== "string"
  ) {
    throw new Error("The API returned an invalid flight-session response");
  }
  redirectWith("notice", `Flight session ready: ${body.id}`);
}

export async function submitFlight(data: FormData): Promise<void> {
  const flightId = formString(data, "flight_id");
  const response = await request(
    `/flight-sessions/${encodeURIComponent(flightId)}/submit`,
    { method: "POST" },
  );
  if (!response.ok) {
    redirectWith("error", await apiError(response));
  }
  redirectWith("notice", "Flight submitted for completion.");
}
