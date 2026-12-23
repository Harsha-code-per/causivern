import { RUN_TIMEOUT_MS, apiFetch, getApiConfig } from "../../../../../lib/api";
import { handleStartRun } from "../../../../../lib/incident-upload";
import { webAuthStatus } from "../../../../../lib/web-auth";

export async function POST(
  request: Request,
  context: { params: Promise<{ incidentId: string }> },
): Promise<Response> {
  const { incidentId } = await context.params;
  const config = getApiConfig();
  return handleStartRun(request, incidentId, {
    hasConfig: config !== null,
    authStatus: webAuthStatus,
    fetchUpstream: (path, init) => apiFetch(config!, path, init, RUN_TIMEOUT_MS),
  });
}
