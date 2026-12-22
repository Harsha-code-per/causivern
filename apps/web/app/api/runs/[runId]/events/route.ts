import { apiFetch, getApiConfig } from "../../../../../lib/api";
import { handleRunEventsProxy } from "../../../../../lib/run-progress";
import { webAuthStatus } from "../../../../../lib/web-auth";

export async function GET(
  request: Request,
  context: { params: Promise<{ runId: string }> },
): Promise<Response> {
  const { runId } = await context.params;
  const config = getApiConfig();
  return handleRunEventsProxy(request, runId, {
    hasConfig: config !== null,
    authStatus: webAuthStatus,
    fetchUpstream: (path) =>
      apiFetch(config!, path, { headers: { Accept: "application/json" } }),
  });
}
