import { apiFetch, getApiConfig } from "../../../../../../lib/api";
import { isAllowedOrigin, requireReviewer } from "../../../../../../lib/web-auth";
import { isValidProvider, noStoreJson } from "../../../../../../lib/byok";

export async function POST(
  request: Request,
  context: { params: Promise<{ provider: string }> },
): Promise<Response> {
  if (!isAllowedOrigin(request)) {
    return noStoreJson({ detail: "cross-origin request denied" }, 403);
  }
  const { provider } = await context.params;
  if (!isValidProvider(provider)) {
    return noStoreJson({ detail: "unsupported provider" }, 400);
  }
  const config = getApiConfig();
  if (!config) {
    return noStoreJson({ detail: "live API is not configured" }, 503);
  }
  const denied = requireReviewer(request);
  if (denied) return denied;

  const reqUrl = new URL(request.url);
  const confirmed = reqUrl.searchParams.get("free_access_confirmed") === "true";

  try {
    const upstream = await apiFetch(
      config,
      `/settings/providers/${encodeURIComponent(provider)}/discover?free_access_confirmed=${confirmed ? "true" : "false"}`,
      { method: "POST" },
      20_000,
    );
    const text = await upstream.text();
    try {
      return noStoreJson(JSON.parse(text), upstream.status);
    } catch {
      return noStoreJson(
        { detail: upstream.ok ? "unexpected API response" : "discovery failed" },
        upstream.ok ? 502 : upstream.status,
      );
    }
  } catch {
    return noStoreJson({ detail: "could not reach the Causivern API" }, 502);
  }
}
