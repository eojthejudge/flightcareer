import { apiIsHealthy } from "../../../lib/health";

export const dynamic = "force-dynamic";

export async function GET() {
  const healthy = await apiIsHealthy();
  return Response.json(
    { status: healthy ? "ok" : "unavailable" },
    { status: healthy ? 200 : 503 },
  );
}
