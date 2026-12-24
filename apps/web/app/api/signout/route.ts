import { handleSignOut } from "../../../lib/account-forms";
import { apiFetch, getApiConfig } from "../../../lib/api";

export async function POST(request: Request): Promise<Response> {
  const config = getApiConfig();
  return handleSignOut(request, { fetchUpstream: config && ((path, init) => apiFetch(config, path, init)) });
}
