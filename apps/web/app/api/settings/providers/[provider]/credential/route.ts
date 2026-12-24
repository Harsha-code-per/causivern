import { apiFetch, getApiConfig } from "../../../../../../lib/api";
import { isAllowedOrigin, requireOperator } from "../../../../../../lib/web-auth";
import {
  isValidProvider,
  noStoreJson,
  readBoundedText,
} from "../../../../../../lib/byok";

const MAX_KEY_BODY_BYTES = 4096;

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
  const denied = requireOperator(request);
  if (denied) return denied;

  const read = await readBoundedText(request, MAX_KEY_BODY_BYTES);
  if (!read.ok) return noStoreJson({ detail: read.detail }, read.status);

  let parsed: unknown;
  try {
    parsed = JSON.parse(read.text);
  } catch {
    return noStoreJson({ detail: "invalid JSON body" }, 400);
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    return noStoreJson({ detail: "invalid credential payload" }, 422);
  }
  const apiKey = (parsed as Record<string, unknown>).api_key;
  if (typeof apiKey !== "string" || apiKey.trim().length === 0 || apiKey.length > 2048) {
    return noStoreJson({ detail: "invalid credential format" }, 422);
  }

  try {
    const upstream = await apiFetch(
      config,
      `/settings/providers/${encodeURIComponent(provider)}/credential`,
      {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ api_key: apiKey }),
      },
    );
    const text = await upstream.text();
    try {
      return noStoreJson(JSON.parse(text), upstream.status);
    } catch {
      return noStoreJson(
        { detail: upstream.ok ? "unexpected API response" : "credential update failed" },
        upstream.ok ? 502 : upstream.status,
      );
    }
  } catch {
    return noStoreJson({ detail: "could not reach the Causivern API" }, 502);
  }
}

export async function DELETE(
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
  const denied = requireOperator(request);
  if (denied) return denied;
  try {
    const upstream = await apiFetch(
      config,
      `/settings/providers/${encodeURIComponent(provider)}/credential`,
      { method: "DELETE" },
    );
    const text = await upstream.text();
    try {
      return noStoreJson(JSON.parse(text), upstream.status);
    } catch {
      return noStoreJson(
        { detail: upstream.ok ? "unexpected API response" : "credential delete failed" },
        upstream.ok ? 502 : upstream.status,
      );
    }
  } catch {
    return noStoreJson({ detail: "could not reach the Causivern API" }, 502);
  }
}
