import { getApiConfig } from "../../../lib/api";

const NO_STORE = { "Cache-Control": "no-store" };
const FRESH_MS = 30_000;

let readyAt = Number.NEGATIVE_INFINITY;
let pending: Promise<boolean> | null = null;

/** One request to the host at a time, however many visitors ask. It carries no credentials. */
function askHost(baseUrl: string): Promise<boolean> {
  pending ??= fetch(`${baseUrl}/health`, { cache: "no-store", redirect: "error", signal: AbortSignal.timeout(20_000) })
    .then((response) => response.ok, () => false)
    .then((ok) => {
      if (ok) readyAt = Date.now();
      return ok;
    })
    .finally(() => {
      pending = null;
    });
  return pending;
}

// Public on purpose: visitors to the landing page wake the sleeping API host before they need
// it. It takes no input and never touches reviewer or incident data. While the host sleeps, the
// answer names its public health address, because its gateway only lets a real browser wake it.
export async function GET(): Promise<Response> {
  const config = getApiConfig();
  if (!config) return Response.json({ state: "sample" }, { headers: NO_STORE });
  const ready = Date.now() - readyAt < FRESH_MS || (await askHost(config.baseUrl));
  if (ready) return Response.json({ state: "ready" }, { headers: NO_STORE });
  const host = config.baseUrl.startsWith("https:") ? `${config.baseUrl}/health` : undefined;
  return Response.json({ state: "waking", host }, { headers: NO_STORE });
}
