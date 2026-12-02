export async function apiIsHealthy(): Promise<boolean> {
  const apiUrl = process.env.API_BASE_URL;
  if (!apiUrl) {
    console.error("API_BASE_URL is not configured");
    return false;
  }

  try {
    const response = await fetch(new URL("/health", apiUrl), {
      cache: "no-store",
      signal: AbortSignal.timeout(3000),
    });
    if (!response.ok) {
      console.error(`API health check returned ${response.status}`);
      return false;
    }
    return true;
  } catch (error) {
    console.error("API health check failed", error);
    return false;
  }
}
