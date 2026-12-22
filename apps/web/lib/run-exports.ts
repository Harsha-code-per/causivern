// Pure helpers and injectable proxy handler for run export downloads (#86).
// Keeps handler logic testable under `node --test` without Next.js runtime globals.

const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const REV_RE = /^[1-9][0-9]*$/;

export type ExportKind = "package" | "trace";

const EXPORT_META: Record<
  ExportKind,
  { upstreamPath: string; fileSuffix: string; label: string }
> = {
  package: {
    upstreamPath: "package",
    fileSuffix: "package.json",
    label: "JSON approval package",
  },
  trace: {
    upstreamPath: "trace",
    fileSuffix: "trace.json",
    label: "Audit trace",
  },
};

export function validateRevisionParam(
  revParam: string | null,
): { ok: true; query: string; revision: string | null } | { ok: false; detail: string } {
  if (revParam === null) return { ok: true, query: "", revision: null };
  if (!REV_RE.test(revParam)) {
    return { ok: false, detail: "invalid revision" };
  }
  return { ok: true, query: `?revision=${revParam}`, revision: revParam };
}

export function exportFilename(
  kind: ExportKind,
  runId: string,
  revision: string | null,
): string {
  const safeId = UUID_RE.test(runId) ? runId.toLowerCase() : "invalid";
  const revPart = revision !== null && REV_RE.test(revision) ? `-rev-${revision}` : "";
  return `causivern-run-${safeId}${revPart}.${EXPORT_META[kind].fileSuffix}`;
}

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

export type ExportHandlerDeps = {
  hasConfig: boolean;
  authStatus: (authorization: string | null) => 200 | 401 | 503;
  fetchUpstream: (path: string) => Promise<Response>;
};

export async function handleRunJsonExport(
  request: Request,
  runId: string,
  kind: ExportKind,
  deps: ExportHandlerDeps,
): Promise<Response> {
  if (!UUID_RE.test(runId)) {
    return noStoreJson({ detail: "invalid run identifier" }, 400);
  }
  if (!deps.hasConfig) {
    return noStoreJson({ detail: "live API is not configured" }, 503);
  }
  const auth = deps.authStatus(request.headers.get("authorization"));
  if (auth !== 200) {
    return noStoreJson({ detail: "reviewer authentication required" }, auth);
  }
  const url = new URL(request.url);
  const rev = validateRevisionParam(url.searchParams.get("revision"));
  if (!rev.ok) {
    return noStoreJson({ detail: rev.detail }, 400);
  }

  const meta = EXPORT_META[kind];
  let payload: string;
  try {
    const upstream = await deps.fetchUpstream(
      `/runs/${encodeURIComponent(runId)}/${meta.upstreamPath}${rev.query}`,
    );
    if (upstream.status === 401) {
      return noStoreJson({ detail: "API authentication failed" }, 502);
    }
    if (!upstream.ok) {
      return noStoreJson({ detail: `${meta.label} unavailable` }, upstream.status);
    }
    const text = await upstream.text();
    // Ensure upstream returned valid JSON before serving as a downloadable artifact.
    JSON.parse(text);
    payload = text;
  } catch (err) {
    if (err instanceof SyntaxError) {
      return noStoreJson({ detail: `${meta.label} response was invalid JSON` }, 502);
    }
    return noStoreJson({ detail: "could not reach the Causivern API" }, 502);
  }

  return new Response(payload, {
    status: 200,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Content-Disposition": `attachment; filename="${exportFilename(kind, runId, rev.revision)}"`,
      "X-Content-Type-Options": "nosniff",
      "Cache-Control": "no-store",
    },
  });
}
