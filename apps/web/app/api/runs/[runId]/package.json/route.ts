import { apiFetch, getApiConfig } from "../../../../../lib/api";
import { handleRunJsonExport } from "../../../../../lib/run-exports";
import { webAuthStatus } from "../../../../../lib/web-auth";

export async function GET(
  request: Request,
  context: { params: Promise<{ runId: string }> },
): Promise<Response> {
  const { runId } = await context.params;
  const config = getApiConfig();
  return handleRunJsonExport(request, runId, "package", {
    hasConfig: config !== null,
    authStatus: webAuthStatus,
    fetchUpstream: (path) =>
      apiFetch(config!, path, { headers: { Accept: "application/json" } }),
  });
}
