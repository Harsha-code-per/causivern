import { RUN_TIMEOUT_MS, apiFetch, callerFor } from "../../../../../lib/api";
import { handleStartRun } from "../../../../../lib/incident-upload";

export async function POST(
  request: Request,
  context: { params: Promise<{ incidentId: string }> },
): Promise<Response> {
  const { incidentId } = await context.params;
  const caller = callerFor(request.headers);
  return handleStartRun(request, incidentId, {
    hasConfig: caller.hasConfig,
    authStatus: () => caller.status,
    fetchUpstream: (path, init) => apiFetch(caller.config!, path, init, RUN_TIMEOUT_MS),
  });
}
