// Server-only helpers for talking to the authenticated Causivern API.
// Never import this module from client components: CAUSIVERN_API_TOKEN stays on the server.
import type { ApprovalPackage, Incident, Run } from "./contracts.generated";
import { accessStatus, sessionToken } from "./web-auth.ts";

const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const DEFAULT_TIMEOUT_MS = 8000;
const HOSTED_TIMEOUT_MS = 90_000;
// Starting a run or requesting another investigation waits for the whole investigation.
// ponytail: synchronous runs need a long timeout; drop this once runs are asynchronous (#85).
export const RUN_TIMEOUT_MS = 120_000;
export const PAGE_SIZE = 25;

// The bearer token may travel over plain HTTP only to loopback or to the Compose
// service `api` on the private bridge network; everything else must use HTTPS.
const LOOPBACK_HOSTS = new Set(["localhost", "127.0.0.1", "[::1]"]);

export type ApiConfig = {
  baseUrl: string;
  token: string;
};

export function isUuid(value: string): boolean {
  return UUID_RE.test(value);
}

export function getApiConfig(): ApiConfig | null {
  const rawUrl = process.env.CAUSIVERN_API_URL?.trim();
  const token = process.env.CAUSIVERN_API_TOKEN?.trim();
  if (!rawUrl || !token) return null;
  let parsed: URL;
  try {
    parsed = new URL(rawUrl);
  } catch {
    return null;
  }
  const composeHttp = process.env.CAUSIVERN_COMPOSE_NETWORK === "1" && parsed.origin === "http://api:8000";
  if (
    (parsed.protocol !== "https:" && !(parsed.protocol === "http:" && (LOOPBACK_HOSTS.has(parsed.hostname) || composeHttp))) ||
    parsed.username ||
    parsed.password ||
    parsed.search ||
    parsed.hash
  ) {
    return null;
  }
  return { baseUrl: parsed.toString().replace(/\/+$/, ""), token };
}

export type Caller = { hasConfig: boolean; status: 200 | 401; config: ApiConfig | null };

/** Who is asking, and the API credentials to use for them: a signed-in account always acts
 *  with its own session, so the API keeps it inside its own workspace. */
export function callerFor(headers: Headers): Caller {
  const operator = getApiConfig();
  const status = accessStatus(headers);
  const session = sessionToken(headers.get("cookie"));
  const config = !operator || status !== 200 ? null : session ? { ...operator, token: session } : operator;
  return { hasConfig: operator !== null, status, config };
}

/** The API no longer accepts this session. */
export class SignedOutError extends Error {}

export async function apiFetch(
  config: ApiConfig,
  path: string,
  init: RequestInit = {},
  timeoutMs = config.baseUrl.startsWith("https://") ? HOSTED_TIMEOUT_MS : DEFAULT_TIMEOUT_MS,
): Promise<Response> {
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${config.token}`);
  if (!headers.has("Accept")) headers.set("Accept", "application/json");
  return fetch(`${config.baseUrl}${path}`, {
    ...init,
    headers,
    cache: "no-store",
    redirect: "error",
    // Honor the caller's abort (navigation, run switch) as well as the timeout.
    signal: init.signal
      ? AbortSignal.any([init.signal, AbortSignal.timeout(timeoutMs)])
      : AbortSignal.timeout(timeoutMs),
  });
}

export type LiveWorkspaceSnapshot = {
  packages: ApprovalPackage[];
  latestRuns: Record<string, Run>;
  totalIncidents: number;
  unstartedCount: number;
  skippedCount: number;
  unavailable: { incident: Incident; status: "unstarted" | "unavailable" }[];
  offset: number;
  hasMore: boolean;
};

export async function fetchLiveWorkspace(
  config: ApiConfig, offset = 0,
): Promise<LiveWorkspaceSnapshot> {
  const listing = await apiFetch(config, `/incidents?limit=${PAGE_SIZE + 1}&offset=${offset}`);
  if (listing.status === 401) throw new SignedOutError("session ended");
  if (!listing.ok) throw new Error("incident listing unavailable");
  const page = (await listing.json()) as Incident[];
  const incidents = page.slice(0, PAGE_SIZE);
  const unavailable: LiveWorkspaceSnapshot["unavailable"] = [];
  const packages: ApprovalPackage[] = [];
  const latestRuns: Record<string, Run> = {};
  let unstartedCount = 0;
  let skippedCount = 0;

  // Bounded fan-out; Promise.allSettled prevents one slow incident from breaking all others.
  const results = await Promise.allSettled(
    incidents.map(async (incident) => {
      if (!isUuid(incident.id)) return { kind: "skipped" as const };
      const runsRes = await apiFetch(
        config,
        `/incidents/${encodeURIComponent(incident.id)}/runs?limit=1`,
      );
      if (!runsRes.ok) return { kind: "skipped" as const };
      const runs = (await runsRes.json()) as Run[];
      const latest = runs[0];
      if (!latest || !isUuid(latest.id)) return { kind: "unstarted" as const };
      const pkgRes = await apiFetch(
        config,
        `/runs/${encodeURIComponent(latest.id)}/package?revision=${latest.revision}`,
      );
      if (!pkgRes.ok) return { kind: "skipped" as const };
      const pkg = (await pkgRes.json()) as ApprovalPackage;
      // Use the package's own embedded run so revision and evidence always match.
      if (pkg.run.id !== latest.id || pkg.run.revision !== latest.revision || pkg.incident.id !== incident.id) return { kind: "skipped" as const };
      return { kind: "ready" as const, incidentId: incident.id, pkg, latest };
    }),
  );

  for (const [index, outcome] of results.entries()) {
    if (outcome.status === "rejected" || outcome.value.kind === "skipped") {
      skippedCount += 1;
      unavailable.push({ incident: incidents[index], status: "unavailable" });
      continue;
    }
    if (outcome.value.kind === "unstarted") {
      unstartedCount += 1;
      unavailable.push({ incident: incidents[index], status: "unstarted" });
      continue;
    }
    latestRuns[outcome.value.incidentId] = outcome.value.latest;
    packages.push(outcome.value.pkg);
  }
  return {
    packages,
    latestRuns,
    totalIncidents: incidents.length,
    unstartedCount,
    skippedCount,
    unavailable, offset, hasMore: page.length > PAGE_SIZE,
  };
}
