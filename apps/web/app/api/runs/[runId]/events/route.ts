import { apiFetch, callerFor } from "../../../../../lib/api";
import { handleRunEvents } from "../../../../../lib/run-progress";

export async function GET(
  request: Request,
  context: { params: Promise<{ runId: string }> },
): Promise<Response> {
  const { runId } = await context.params;
  const caller = callerFor(request.headers);
  return handleRunEvents(request, runId, {
    hasConfig: caller.hasConfig,
    authStatus: () => caller.status,
    fetchUpstream: (path) => apiFetch(caller.config!, path),
  });
}
