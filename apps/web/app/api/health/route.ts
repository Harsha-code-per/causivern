import { apiFetch, callerFor } from "../../../lib/api";

const NO_STORE = { "Cache-Control": "no-store" };

// Workspace heartbeat: is the live API answering, and how fast. Returns no API data.
export async function GET(request: Request): Promise<Response> {
  const caller = callerFor(request.headers);
  if (!caller.hasConfig) return Response.json({ mode: "sample" }, { headers: NO_STORE });
  if (caller.status !== 200) return Response.json({ detail: "sign in first" }, { status: caller.status, headers: NO_STORE });
  const started = performance.now();
  try {
    const upstream = await apiFetch(caller.config!, "/health", {}, 10_000);
    const latencyMs = Math.round(performance.now() - started);
    return Response.json({ mode: "live", ok: upstream.ok, latencyMs }, { headers: NO_STORE });
  } catch {
    return Response.json({ mode: "live", ok: false, latencyMs: null }, { status: 502, headers: NO_STORE });
  }
}
