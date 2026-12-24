// Pure helpers and injectable proxy handlers for incident bundle upload and run start (#84).
// Keeps handler logic testable under `node --test` without Next.js runtime imports.

import { isAllowedOrigin } from "./web-auth.ts";

const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export const MAX_BUNDLE_BYTES = 4 * 1024 * 1024;
export const MAX_START_RUN_BYTES = 16 * 1024;

function noStoreJson(body: unknown, status: number): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
    },
  });
}

/** Zip archives start with these four bytes. */
export const isZip = (bytes: Uint8Array): boolean =>
  bytes[0] === 0x50 && bytes[1] === 0x4b && bytes[2] === 3 && bytes[3] === 4;

export async function readBoundedText(
  request: Request,
  limitBytes: number,
  label: string,
): Promise<{ ok: true; text: string } | { ok: false; status: number; detail: string }> {
  const read = await readBoundedBytes(request, limitBytes, label);
  if (!read.ok) return read;
  try {
    return { ok: true, text: new TextDecoder("utf-8", { fatal: true }).decode(read.bytes) };
  } catch {
    return { ok: false, status: 400, detail: "invalid UTF-8 request body" };
  }
}

async function readBoundedBytes(
  request: Request,
  limitBytes: number,
  label: string,
): Promise<{ ok: true; bytes: Uint8Array<ArrayBuffer> } | { ok: false; status: number; detail: string }> {
  const declared = request.headers.get("content-length");
  if (declared !== null) {
    if (!/^[0-9]+$/.test(declared)) {
      return { ok: false, status: 400, detail: "invalid content-length" };
    }
    if (Number(declared) > limitBytes) {
      return { ok: false, status: 413, detail: `${label} exceeds size limit` };
    }
  }
  const stream = request.body;
  if (!stream) {
    return { ok: true, bytes: new Uint8Array(0) };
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
        return { ok: false, status: 413, detail: `${label} exceeds size limit` };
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
  return { ok: true, bytes: merged };
}

function safeIngestError(status: number): string {
  if (status === 400 || status === 422) {
    return "The API could not read this incident. Check that the file holds records such as logs, configs or alerts, and no secrets.";
  }
  if (status === 409) {
    return "An incident bundle with this identifier already exists with different content.";
  }
  if (status === 413) {
    return "Incident bundle exceeds the 4 MiB size limit.";
  }
  if (status === 507) {
    return "Your workspace is full (20 MiB).";
  }
  if (status === 401 || status === 403) {
    return "Your session has ended. Sign in again.";
  }
  if (status === 503) {
    return "Causivern API storage is temporarily unavailable.";
  }
  return `Bundle upload failed (${status}).`;
}

function safeStartRunError(status: number): string {
  if (status === 404) {
    return "Incident was not found.";
  }
  if (status === 409) {
    return "An investigation is already active. Retry with the same request key.";
  }
  if (status === 400 || status === 422) {
    return "Invalid start-investigation request.";
  }
  if (status === 429) {
    return "You have used today's 30 investigations. The count resets at midnight UTC.";
  }
  if (status === 401 || status === 403) {
    return "Your session has ended. Sign in again.";
  }
  if (status === 503) {
    return "Causivern API is temporarily unavailable.";
  }
  return `Could not start investigation (${status}).`;
}

export type IncidentProxyDeps = {
  hasConfig: boolean;
  configuredOrigin?: string;
  authStatus: (authorization: string | null) => 200 | 401 | 503;
  fetchUpstream: (path: string, init: RequestInit) => Promise<Response>;
};

export async function handleIngestIncident(
  request: Request,
  deps: IncidentProxyDeps,
): Promise<Response> {
  if (!isAllowedOrigin(request, deps.configuredOrigin)) {
    return noStoreJson({ detail: "cross-origin bundle upload denied" }, 403);
  }
  if (!deps.hasConfig) {
    return noStoreJson(
      { detail: "live API is not configured; bundles cannot be uploaded in fixture mode" },
      503,
    );
  }
  const auth = deps.authStatus(request.headers.get("authorization"));
  if (auth !== 200) {
    return noStoreJson({ detail: "sign in first" }, auth);
  }
  const read = await readBoundedBytes(request, MAX_BUNDLE_BYTES, "incident bundle");
  if (!read.ok) {
    return noStoreJson({ detail: read.detail }, read.status);
  }
  const zip = isZip(read.bytes);
  // The API unpacks archives itself, in memory and with its own limits.
  if (!zip) {
    let parsed: unknown;
    try {
      const text = new TextDecoder("utf-8", { fatal: true }).decode(read.bytes);
      if (!text.trim()) return noStoreJson({ detail: "incident bundle file is empty" }, 400);
      parsed = JSON.parse(text);
    } catch {
      // Never echo raw bundle content.
      return noStoreJson({ detail: "incident bundle must be valid JSON or a zip" }, 400);
    }
    if (!parsed || typeof parsed !== "object") {
      return noStoreJson({ detail: "incident must be a JSON object or list" }, 422);
    }
  }

  try {
    const upstream = await deps.fetchUpstream("/incidents", {
      method: "POST",
      headers: { "Content-Type": zip ? "application/zip" : "application/json", Accept: "application/json" },
      body: read.bytes,
    });
    if (!upstream.ok) {
      return noStoreJson({ detail: safeIngestError(upstream.status) }, upstream.status);
    }
    const data = (await upstream.json()) as { id?: unknown; signals?: unknown };
    if (typeof data.id !== "string" || !UUID_RE.test(data.id)) {
      return noStoreJson({ detail: "API returned an invalid incident identifier" }, 502);
    }
    return noStoreJson({ id: data.id }, upstream.status);
  } catch {
    return noStoreJson({ detail: "could not reach the Causivern API" }, 502);
  }
}

export async function handleStartRun(
  request: Request,
  incidentId: string,
  deps: IncidentProxyDeps,
): Promise<Response> {
  if (!isAllowedOrigin(request, deps.configuredOrigin)) {
    return noStoreJson({ detail: "cross-origin start-investigation request denied" }, 403);
  }
  if (!UUID_RE.test(incidentId)) {
    return noStoreJson({ detail: "invalid incident identifier" }, 400);
  }
  if (!deps.hasConfig) {
    return noStoreJson(
      { detail: "live API is not configured; investigations cannot be started in fixture mode" },
      503,
    );
  }
  const auth = deps.authStatus(request.headers.get("authorization"));
  if (auth !== 200) {
    return noStoreJson({ detail: "sign in first" }, auth);
  }
  const read = await readBoundedText(request, MAX_START_RUN_BYTES, "start-run request");
  if (!read.ok) {
    return noStoreJson({ detail: read.detail }, read.status);
  }
  let parsed: unknown;
  try {
    parsed = read.text.trim() ? JSON.parse(read.text) : {};
  } catch {
    return noStoreJson({ detail: "invalid JSON body" }, 400);
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    return noStoreJson({ detail: "invalid start-run payload" }, 422);
  }
  const rawKey = (parsed as Record<string, unknown>).idempotency_key;
  if (typeof rawKey !== "string" || !UUID_RE.test(rawKey)) {
    return noStoreJson({ detail: "idempotency_key must be a UUID" }, 422);
  }

  try {
    const upstream = await deps.fetchUpstream(
      `/incidents/${encodeURIComponent(incidentId)}/runs`,
      {
        method: "POST",
        // The API answers at once and keeps investigating; the page then follows the run.
        headers: { "Content-Type": "application/json", Accept: "application/json", Prefer: "respond-async" },
        body: JSON.stringify({ idempotency_key: rawKey }),
      },
    );
    if (upstream.status === 409 && !upstream.headers.has("Retry-After")) {
      const existing = await deps.fetchUpstream(`/incidents/${encodeURIComponent(incidentId)}/runs?limit=1`, { method: "GET" });
      if (existing.ok) {
        const runs = await existing.json() as { id?: unknown; state?: unknown; revision?: unknown }[];
        const run = runs[0];
        if (typeof run?.id === "string" && UUID_RE.test(run.id) && (run.state === "awaiting_review" || run.state === "investigating")) {
          return noStoreJson({ id: run.id, state: run.state, revision: run.revision }, 200);
        }
      }
    }
    if (!upstream.ok) {
      return noStoreJson({ detail: safeStartRunError(upstream.status) }, upstream.status);
    }
    const data = (await upstream.json()) as { id?: unknown; state?: unknown; revision?: unknown };
    if (typeof data.id !== "string" || !UUID_RE.test(data.id)) {
      return noStoreJson({ detail: "API returned an invalid run identifier" }, 502);
    }
    return noStoreJson(
      {
        id: data.id,
        state: typeof data.state === "string" ? data.state : undefined,
        revision: typeof data.revision === "number" ? data.revision : undefined,
      },
      upstream.status,
    );
  } catch {
    return noStoreJson({ detail: "could not reach the Causivern API" }, 502);
  }
}
