import { apiFetch, getApiConfig } from "../../../../../../lib/api";
import { isAllowedOrigin, requireReviewer } from "../../../../../../lib/web-auth";
import {
  isValidProvider,
  noStoreJson,
  readBoundedText,
} from "../../../../../../lib/byok";

const ENV_NAME_RE = /^[A-Z][A-Z0-9_]{0,127}$/;

export async function PUT(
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

  const read = await readBoundedText(request, 2048);
  if (!read.ok) return noStoreJson({ detail: read.detail }, read.status);

  let parsed: unknown;
  try {
    parsed = JSON.parse(read.text);
  } catch {
    return noStoreJson({ detail: "invalid JSON body" }, 400);
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    return noStoreJson({ detail: "invalid env reference payload" }, 422);
  }
  const envVar = (parsed as Record<string, unknown>).env_var;
  if (typeof envVar !== "string" || !ENV_NAME_RE.test(envVar)) {
    return noStoreJson({ detail: "invalid environment variable name" }, 422);
  }

  try {
    const upstream = await apiFetch(
      config,
      `/settings/providers/${encodeURIComponent(provider)}/env-reference`,
      {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ env_var: envVar }),
      },
    );
    const text = await upstream.text();
    try {
      return noStoreJson(JSON.parse(text), upstream.status);
    } catch {
      return noStoreJson(
        { detail: upstream.ok ? "unexpected API response" : "env binding failed" },
        upstream.ok ? 502 : upstream.status,
      );
    }
  } catch {
    return noStoreJson({ detail: "could not reach the Causivern API" }, 502);
  }
}
