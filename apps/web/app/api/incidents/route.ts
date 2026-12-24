import { apiFetch, callerFor } from "../../../lib/api";
import { handleIngestIncident } from "../../../lib/incident-upload";

export async function POST(request: Request): Promise<Response> {
  const caller = callerFor(request.headers);
  return handleIngestIncident(request, {
    hasConfig: caller.hasConfig,
    authStatus: () => caller.status,
    fetchUpstream: (path, init) => apiFetch(caller.config!, path, init),
  });
}
