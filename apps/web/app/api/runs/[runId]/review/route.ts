import { NextResponse } from "next/server";
import { apiFetch, getApiConfig, isUuid } from "../../../../../lib/api";
import type { Decision } from "../../../../../lib/contracts.generated";

const MAX_BODY_BYTES = 16 * 1024;
const MAX_FEEDBACK_CHARS = 4000;
const VALID_DECISIONS = new Set<Decision>([
  "approve",
  "reject",
  "request_investigation",
]);

function noStoreJson(body: unknown, status: number): NextResponse {
  return NextResponse.json(body, {
    status,
    headers: { "Cache-Control": "no-store" },
  });
}

export async function POST(
  request: Request,
  context: { params: Promise<{ runId: string }> },
): Promise<NextResponse> {
  const { runId } = await context.params;
  if (!isUuid(runId)) {
    return noStoreJson({ detail: "invalid run identifier" }, 400);
  }
  const config = getApiConfig();
  if (!config) {
    return noStoreJson(
      { detail: "live API is not configured; reviews cannot be submitted in fixture mode" },
      503,
    );
  }

  let rawBody: string;
  try {
    rawBody = await request.text();
  } catch {
    return noStoreJson({ detail: "could not read request body" }, 400);
  }
  if (Buffer.byteLength(rawBody, "utf8") > MAX_BODY_BYTES) {
    return noStoreJson({ detail: "review request exceeds size limit" }, 413);
  }

  let parsed: unknown;
  try {
    parsed = JSON.parse(rawBody);
  } catch {
    return noStoreJson({ detail: "invalid JSON body" }, 400);
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    return noStoreJson({ detail: "invalid review payload" }, 422);
  }

  const input = parsed as Record<string, unknown>;
  const revision = input.revision;
  const idempotencyKey = input.idempotency_key;
  const decision = input.decision;
  const feedback = input.feedback;

  if (typeof revision !== "number" || !Number.isInteger(revision) || revision < 1) {
    return noStoreJson({ detail: "revision must be a positive integer" }, 422);
  }
  if (typeof idempotencyKey !== "string" || !isUuid(idempotencyKey)) {
    return noStoreJson({ detail: "idempotency_key must be a UUID" }, 422);
  }
  if (typeof decision !== "string" || !VALID_DECISIONS.has(decision as Decision)) {
    return noStoreJson({ detail: "unsupported review decision" }, 422);
  }
  if (
    feedback !== undefined &&
    feedback !== null &&
    (typeof feedback !== "string" || feedback.length > MAX_FEEDBACK_CHARS)
  ) {
    return noStoreJson(
      { detail: `feedback must be text up to ${MAX_FEEDBACK_CHARS} characters` },
      422,
    );
  }

  const trimmedFeedback =
    typeof feedback === "string" && feedback.trim().length > 0 ? feedback.trim() : null;

  let upstream: Response;
  try {
    upstream = await apiFetch(
      config,
      `/runs/${encodeURIComponent(runId)}/review`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          revision,
          idempotency_key: idempotencyKey,
          decision,
          feedback: trimmedFeedback,
        }),
      },
      10_000,
    );
  } catch {
    return noStoreJson({ detail: "could not reach the Causivern API" }, 502);
  }

  const text = await upstream.text();
  try {
    return noStoreJson(JSON.parse(text), upstream.status);
  } catch {
    return noStoreJson(
      { detail: upstream.ok ? "unexpected API response" : "review request rejected" },
      upstream.ok ? 502 : upstream.status,
    );
  }
}
