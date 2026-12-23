import { apiFetch, getApiConfig } from "../../../lib/api";
import { requireReviewer } from "../../../lib/web-auth";

const NO_STORE = { "Cache-Control": "no-store" };

// Reviewer heartbeat: is the live API answering, and how fast. Returns no API data.
export async function GET(request: Request): Promise<Response> {
  const config = getApiConfig();
  if (!config) return Response.json({ mode: "sample" }, { headers: NO_STORE });
  const denied = requireReviewer(request);
  if (denied) return denied;
  const started = performance.now();
  try {
    const upstream = await apiFetch(config, "/health", {}, 10_000);
    const latencyMs = Math.round(performance.now() - started);
    return Response.json({ mode: "live", ok: upstream.ok, latencyMs }, { headers: NO_STORE });
  } catch {
    return Response.json({ mode: "live", ok: false, latencyMs: null }, { status: 502, headers: NO_STORE });
  }
}
