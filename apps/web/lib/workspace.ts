// Workspace data loader. Uses the authenticated live API when CAUSIVERN_API_URL and
// CAUSIVERN_API_TOKEN are configured on the server; otherwise serves validated offline
// synthetic fixtures from scripts/generate_ui_fixtures.py (checked by test_ui_fixtures.py).
import { fetchLiveWorkspace, getApiConfig, type LiveWorkspaceSnapshot } from "./api";
import type { ApprovalPackage, Run } from "./contracts.generated";
import { RECORDED } from "./recorded";
import fixtures from "./workspace-fixtures.json";

// Real recorded agent runs first, then the small hand-built fixtures the UI tests rely on.
const PACKAGES = [
  ...RECORDED.map((run) => run.package),
  ...(fixtures.packages as unknown as ApprovalPackage[]),
];

export type WorkspaceMode = "live" | "fixture";

type PageContext = { page?: Pick<LiveWorkspaceSnapshot, "offset" | "hasMore" | "unavailable"> };
export type WorkspaceResult = PageContext & (
  | {
      status: "ready";
      mode: WorkspaceMode;
      packages: ApprovalPackage[];
      latestRuns: Record<string, Run>;
      notice?: string;
    }
  | { status: "empty"; mode: WorkspaceMode; message?: string }
  | { status: "error"; mode: WorkspaceMode; message: string });

// "fixture" forces synthetic data, for the public demo: it never calls the live API.
export async function loadWorkspace(
  view: string | undefined,
  offset = 0,
  source: "auto" | "fixture" = "auto",
): Promise<WorkspaceResult> {
  if (view === "empty") {
    return { status: "empty", mode: "fixture" };
  }
  if (view === "error") {
    return {
      status: "error",
      mode: "fixture",
      message:
        "Incidents could not be loaded. Reload the page. If this keeps happening, the API is not reachable.",
    };
  }
  const config = source === "auto" ? getApiConfig() : null;
  if (config) {
    try {
      const snapshot = await fetchLiveWorkspace(config, offset);
      if (snapshot.packages.length === 0) {
        if (snapshot.totalIncidents === 0) {
          return { status: "empty", mode: "live", page: snapshot };
        }
        return {
          status: "error",
          mode: "live",
          page: snapshot,
          message:
            snapshot.skippedCount > 0
              ? `${snapshot.totalIncidents} incident(s) exist, but none could be loaded right now.`
              : `${snapshot.totalIncidents} incident(s) exist, but none have started an investigation run yet.`,
        };
      }
      const notes: string[] = [];
      if (snapshot.skippedCount > 0) {
        notes.push(`${snapshot.skippedCount} incident(s) could not be loaded.`);
      }
      if (snapshot.unstartedCount > 0) {
        notes.push(`${snapshot.unstartedCount} incident(s) have no run yet.`);
      }
      return {
        status: "ready",
        mode: "live",
        packages: snapshot.packages,
        latestRuns: snapshot.latestRuns,
        page: snapshot,
        notice: notes.length > 0 ? notes.join(" ") : undefined,
      };
    } catch {
      return {
        status: "error",
        mode: "live",
        message:
          "The live Causivern API could not be reached or rejected the request. Check API health and credentials.",
      };
    }
  }
  const latestRuns: Record<string, Run> = {};
  for (const pkg of PACKAGES) {
    latestRuns[pkg.incident.id] = pkg.run;
  }
  return { status: "ready", mode: "fixture", packages: PACKAGES, latestRuns };
}
