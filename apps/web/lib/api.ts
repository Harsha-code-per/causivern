// Server-only helpers for talking to the authenticated Causivern API.
// Never import this module from client components: CAUSIVERN_API_TOKEN stays on the server.
import type { ApprovalPackage, Incident, Run } from "./contracts.generated";

const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const DEFAULT_TIMEOUT_MS = 8000;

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
  if (
    (parsed.protocol !== "http:" && parsed.protocol !== "https:") ||
    parsed.username ||
    parsed.password ||
    parsed.search ||
    parsed.hash
  ) {
    return null;
  }
  return { baseUrl: parsed.toString().replace(/\/+$/, ""), token };
}

export async function apiFetch(
  config: ApiConfig,
  path: string,
  init: RequestInit = {},
  timeoutMs = DEFAULT_TIMEOUT_MS,
): Promise<Response> {
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${config.token}`);
  if (!headers.has("Accept")) headers.set("Accept", "application/json");
  return fetch(`${config.baseUrl}${path}`, {
    ...init,
    headers,
    cache: "no-store",
    redirect: "error",
    signal: AbortSignal.timeout(timeoutMs),
  });
}

export type LiveWorkspaceSnapshot = {
  packages: ApprovalPackage[];
  latestRuns: Record<string, Run>;
};

export async function fetchLiveWorkspace(
  config: ApiConfig,
): Promise<LiveWorkspaceSnapshot> {
  const incRes = await apiFetch(config, "/incidents?limit=50");
  if (!incRes.ok) {
    throw new Error(`API returned ${incRes.status} while loading incidents.`);
  }
  const incidents = (await incRes.json()) as Incident[];
  const packages: ApprovalPackage[] = [];
  const latestRuns: Record<string, Run> = {};

  // Bounded parallel fetch for the inbox so latency stays predictable.
  const results = await Promise.all(
    incidents.map(async (incident) => {
      if (!isUuid(incident.id)) return null;
      const runsRes = await apiFetch(
        config,
        `/incidents/${encodeURIComponent(incident.id)}/runs?limit=1`,
      );
      if (!runsRes.ok) return null;
      const runs = (await runsRes.json()) as Run[];
      const latest = runs[0];
      if (!latest || !isUuid(latest.id)) return null;
      const pkgRes = await apiFetch(
        config,
        `/runs/${encodeURIComponent(latest.id)}/package`,
      );
      if (!pkgRes.ok) return null;
      const pkg = (await pkgRes.json()) as ApprovalPackage;
      return { incidentId: incident.id, run: latest, pkg };
    }),
  );

  for (const item of results) {
    if (!item) continue;
    latestRuns[item.incidentId] = item.run;
    packages.push({ ...item.pkg, run: item.run });
  }
  return { packages, latestRuns };
}
