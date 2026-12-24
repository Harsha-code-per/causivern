import { handleAccountForm } from "../../../lib/account-forms";
import { apiFetch, getApiConfig } from "../../../lib/api";

export async function POST(request: Request): Promise<Response> {
  const config = getApiConfig();
  return handleAccountForm(request, "signup", {
    fetchUpstream: config && ((path, init) => apiFetch(config, path, init, 20_000)),
  });
}
