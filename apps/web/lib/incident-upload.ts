// Pure helpers and injectable proxy handlers for incident bundle upload and run start (#84).
// Keeps handler logic testable under `node --test` without Next.js runtime imports.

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

export function isAllowedOrigin(
  request: Request,
  configuredOrigin: string | undefined = process.env.CAUSIVERN_WEB_ORIGIN,
): boolean {
  const origin = request.headers.get("origin");
  const allowed = configuredOrigin
    ? [configuredOrigin]
    : ["http://localhost:3000", "http://127.0.0.1:3000"];
  return origin !== null && allowed.includes(origin);
}

export async function readBoundedText(
  request: Request,
  limitBytes: number,
  label: string,
): Promise<{ ok: true; text: string } | { ok: false; status: number; detail: string }> {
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
  try {
    return { ok: true, text: new TextDecoder("utf-8", { fatal: true }).decode(merged) };
  } catch {
    return { ok: false, status: 400, detail: "invalid UTF-8 request body" };
  }
}

function safeIngestError(status: number): string {
  if (status === 400 || status === 422) {
    return "Invalid incident bundle. Provide a valid v1 JSON incident bundle without secrets.";
  }
  if (status === 409) {
    return "An incident bundle with this identifier already exists with different content.";
  }
  if (status === 413) {
    return "Incident bundle exceeds the 4 MiB size limit.";
  }
  if (status === 401 || status === 403) {
    return "API authentication failed for bundle upload.";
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
  if (status === 401 || status === 403) {
    return "API authentication failed when starting investigation.";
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
    return noStoreJson({ detail: "reviewer authentication required" }, auth);
  }
  const read = await readBoundedText(request, MAX_BUNDLE_BYTES, "incident bundle");
  if (!read.ok) {
    return noStoreJson({ detail: read.detail }, read.status);
  }
  if (!read.text.trim()) {
    return noStoreJson({ detail: "incident bundle file is empty" }, 400);
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(read.text);
  } catch {
    // Never echo raw bundle content.
    return noStoreJson({ detail: "incident bundle must be valid JSON" }, 400);
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    return noStoreJson({ detail: "incident bundle must be a JSON object" }, 422);
  }

  try {
    const upstream = await deps.fetchUpstream("/incidents", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: read.text,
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
    return noStoreJson({ detail: "reviewer authentication required" }, auth);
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
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ idempotency_key: rawKey }),
      },
    );
    if (upstream.status === 409 && !upstream.headers.has("Retry-After")) {
      const existing = await deps.fetchUpstream(`/incidents/${encodeURIComponent(incidentId)}/runs?limit=1`, { method: "GET" });
      if (existing.ok) {
        const runs = await existing.json() as { id?: unknown; state?: unknown; revision?: unknown }[];
        const run = runs[0];
        if (typeof run?.id === "string" && UUID_RE.test(run.id) && run.state === "awaiting_review") {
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
