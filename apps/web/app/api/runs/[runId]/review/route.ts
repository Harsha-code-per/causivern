import { NextResponse } from "next/server";
import { isAllowedOrigin } from "../../../../../lib/web-auth";
import { RUN_TIMEOUT_MS, apiFetch, callerFor, isUuid } from "../../../../../lib/api";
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

async function readBoundedText(
  request: Request,
  limitBytes: number,
): Promise<{ ok: true; text: string } | { ok: false; status: number; detail: string }> {
  const declared = request.headers.get("content-length");
  if (declared !== null) {
    if (!/^[0-9]+$/.test(declared)) {
      return { ok: false, status: 400, detail: "invalid content-length" };
    }
    if (Number(declared) > limitBytes) {
      return { ok: false, status: 413, detail: "review request exceeds size limit" };
    }
  }
  const stream = request.body;
  if (!stream) {
    return { ok: true, text: "" };
  }
  const reader = stream.getReader();
  const chunks: Uint8Array[] = [];
  let total = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      total += value.byteLength;
      if (total > limitBytes) {
        await reader.cancel().catch(() => undefined);
        return { ok: false, status: 413, detail: "review request exceeds size limit" };
      }
      chunks.push(value);
    }
  } catch {
    return { ok: false, status: 400, detail: "could not read request body" };
  }
  const merged = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    merged.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return { ok: true, text: new TextDecoder("utf-8").decode(merged) };
}

export async function POST(
  request: Request,
  context: { params: Promise<{ runId: string }> },
): Promise<NextResponse> {
  if (!isAllowedOrigin(request)) {
    return noStoreJson({ detail: "cross-origin review request denied" }, 403);
  }
  const { runId } = await context.params;
  if (!isUuid(runId)) {
    return noStoreJson({ detail: "invalid run identifier" }, 400);
  }
  const caller = callerFor(request.headers);
  if (!caller.hasConfig) {
    return noStoreJson(
      { detail: "live API is not configured; reviews cannot be submitted in fixture mode" },
      503,
    );
  }

  if (caller.status !== 200) return noStoreJson({ detail: "sign in first" }, caller.status);

  const read = await readBoundedText(request, MAX_BODY_BYTES);
  if (!read.ok) {
    return noStoreJson({ detail: read.detail }, read.status);
  }

  let parsed: unknown;
  try {
    parsed = JSON.parse(read.text);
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
  const guardAccepted = input.guard_accepted ?? null;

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

  if (guardAccepted !== null && typeof guardAccepted !== "boolean") {
    return noStoreJson({ detail: "guard_accepted must be true or false" }, 422);
  }

  const trimmedFeedback =
    typeof feedback === "string" && feedback.trim().length > 0 ? feedback.trim() : null;

  let status: number;
  let ok: boolean;
  let text: string;
  try {
    const upstream = await apiFetch(
      caller.config!,
      `/runs/${encodeURIComponent(runId)}/review`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          revision,
          idempotency_key: idempotencyKey,
          decision,
          feedback: trimmedFeedback,
          guard_accepted: guardAccepted,
        }),
      },
      RUN_TIMEOUT_MS,
    );
    status = upstream.status;
    ok = upstream.ok;
    text = await upstream.text();
  } catch {
    return noStoreJson({ detail: "could not reach the Causivern API" }, 502);
  }

  try {
    return noStoreJson(JSON.parse(text), status);
  } catch {
    return noStoreJson(
      { detail: ok ? "unexpected API response" : "review request rejected" },
      ok ? 502 : status,
    );
  }
}
