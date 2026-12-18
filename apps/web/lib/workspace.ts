// Workspace data. Packages come from scripts/generate_ui_fixtures.py, which validates
// every package through the shared contract models (tests/test_ui_fixtures.py checks
// the committed file). The cast below is safe only because of those checks.
import type { ApprovalPackage } from "./contracts.generated";
import fixtures from "./workspace-fixtures.json";

const PACKAGES = fixtures.packages as unknown as ApprovalPackage[];

export type WorkspaceResult =
  | { status: "ready"; packages: ApprovalPackage[] }
  | { status: "empty" }
  | { status: "error"; message: string };

export function loadWorkspace(view: string | undefined): WorkspaceResult {
  if (view === "empty") {
    return { status: "empty" };
  }
  if (view === "error") {
    return {
      status: "error",
      message:
        "Incidents could not be loaded. Reload the page. If this keeps happening, the API is not reachable.",
    };
  }
  return { status: "ready", packages: PACKAGES };
}
