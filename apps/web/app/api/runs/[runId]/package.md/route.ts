import { NextResponse } from "next/server";
import { apiFetch, callerFor, isUuid } from "../../../../../lib/api";

export async function GET(
  request: Request,
  context: { params: Promise<{ runId: string }> },
): Promise<Response> {
  const { runId } = await context.params;
  if (!isUuid(runId)) {
    return NextResponse.json(
      { detail: "invalid run identifier" },
      { status: 400, headers: { "Cache-Control": "no-store" } },
    );
  }
  const caller = callerFor(request.headers);
  if (!caller.hasConfig) {
    return NextResponse.json(
      { detail: "live API is not configured" },
      { status: 503, headers: { "Cache-Control": "no-store" } },
    );
  }

  if (caller.status !== 200) return NextResponse.json({ detail: "sign in first" }, { status: caller.status, headers: { "Cache-Control": "no-store" } });

  const url = new URL(request.url);
  const revParam = url.searchParams.get("revision");
  let query = "";
  if (revParam !== null) {
    if (!/^[1-9][0-9]{0,5}$/.test(revParam)) {
      return NextResponse.json(
        { detail: "invalid revision" },
        { status: 400, headers: { "Cache-Control": "no-store" } },
      );
    }
    query = `?revision=${revParam}`;
  }

  let markdown: string;
  try {
    const upstream = await apiFetch(
      caller.config!,
      `/runs/${encodeURIComponent(runId)}/package.md${query}`,
      { headers: { Accept: "text/markdown" } },
    );
    if (!upstream.ok) {
      return NextResponse.json(
        { detail: "Markdown report unavailable" },
        { status: upstream.status, headers: { "Cache-Control": "no-store" } },
      );
    }
    markdown = await upstream.text();
  } catch {
    return NextResponse.json(
      { detail: "could not reach the Causivern API" },
      { status: 502, headers: { "Cache-Control": "no-store" } },
    );
  }
  return new Response(markdown, {
    status: 200,
    headers: {
      "Content-Type": "text/markdown; charset=utf-8",
      "Content-Disposition": `attachment; filename="causivern-run-${runId}.md"`,
      "X-Content-Type-Options": "nosniff",
      "Cache-Control": "no-store",
    },
  });
}
