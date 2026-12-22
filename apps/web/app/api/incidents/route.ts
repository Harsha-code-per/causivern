import { apiFetch, getApiConfig } from "../../../lib/api";
import { handleIngestIncident } from "../../../lib/incident-upload";
import { webAuthStatus } from "../../../lib/web-auth";

export async function POST(request: Request): Promise<Response> {
  const config = getApiConfig();
  return handleIngestIncident(request, {
    hasConfig: config !== null,
    authStatus: webAuthStatus,
    fetchUpstream: (path, init) => apiFetch(config!, path, init),
  });
}
