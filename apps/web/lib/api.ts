// Server-only helpers for talking to the authenticated Causivern API.
// Never import this module from client components: CAUSIVERN_API_TOKEN stays on the server.
import type { ApprovalPackage, Incident, Run } from "./contracts.generated";

const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const DEFAULT_TIMEOUT_MS = 8000;
const PAGE_SIZE = 50;
const MAX_INCIDENTS = 200;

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
  totalIncidents: number;
  unstartedCount: number;
  skippedCount: number;
};

async function fetchAllIncidents(config: ApiConfig): Promise<Incident[]> {
  const collected: Incident[] = [];
  for (let offset = 0; offset < MAX_INCIDENTS; offset += PAGE_SIZE) {
    const res = await apiFetch(
      config,
      `/incidents?limit=${PAGE_SIZE}&offset=${offset}`,
    );
    if (!res.ok) {
      throw new Error(`API returned ${res.status} while loading incidents.`);
    }
    const page = (await res.json()) as Incident[];
    collected.push(...page);
    if (page.length < PAGE_SIZE) break;
  }
  return collected;
}

export async function fetchLiveWorkspace(
  config: ApiConfig,
): Promise<LiveWorkspaceSnapshot> {
  const incidents = await fetchAllIncidents(config);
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
        `/runs/${encodeURIComponent(latest.id)}/package`,
      );
      if (!pkgRes.ok) return { kind: "skipped" as const };
      const pkg = (await pkgRes.json()) as ApprovalPackage;
      // Use the package's own embedded run so revision and evidence always match.
      return { kind: "ready" as const, incidentId: incident.id, pkg };
    }),
  );

  for (const outcome of results) {
    if (outcome.status === "rejected" || outcome.value.kind === "skipped") {
      skippedCount += 1;
      continue;
    }
    if (outcome.value.kind === "unstarted") {
      unstartedCount += 1;
      continue;
    }
    latestRuns[outcome.value.incidentId] = outcome.value.pkg.run;
    packages.push(outcome.value.pkg);
  }
  return {
    packages,
    latestRuns,
    totalIncidents: incidents.length,
    unstartedCount,
    skippedCount,
  };
}
