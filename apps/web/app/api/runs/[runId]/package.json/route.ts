import { apiFetch, callerFor } from "../../../../../lib/api";
import { handleRunJsonExport } from "../../../../../lib/run-exports";

export async function GET(
  request: Request,
  context: { params: Promise<{ runId: string }> },
): Promise<Response> {
  const { runId } = await context.params;
  const caller = callerFor(request.headers);
  return handleRunJsonExport(request, runId, "package", {
    hasConfig: caller.hasConfig,
    authStatus: () => caller.status,
    fetchUpstream: (path) =>
      apiFetch(caller.config!, path, { headers: { Accept: "application/json" } }),
  });
}
