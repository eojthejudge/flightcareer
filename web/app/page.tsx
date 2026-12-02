import { apiIsHealthy } from "../lib/health";

export const dynamic = "force-dynamic";

export default async function Home() {
  const healthy = await apiIsHealthy();

  return (
    <main>
      <h1>FlightCareer</h1>
      <p>Your self-hosted flight career is taking shape.</p>
      <p role="status">
        API and database:{" "}
        <strong>{healthy ? "available" : "unavailable"}</strong>
      </p>
    </main>
  );
}
