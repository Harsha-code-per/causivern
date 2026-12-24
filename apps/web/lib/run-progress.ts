// Follows one running investigation through the reviewer proxy (#85).
// It polls only while the page is visible and the run is unfinished, so an idle or hidden
// tab never keeps the free API awake.
import type { RunEvent, RunState } from "./contracts.generated";

export type Step = Pick<RunEvent, "sequence" | "occurred_at" | "kind" | "summary">;
export type RunUpdate = { events: Step[]; state: RunState; problem: string | null };

/** Drops bookkeeping such as "partial" or "awaiting_review", which means nothing to a reader. */
export const readableSteps = <T extends { summary: string }>(events: readonly T[]): T[] =>
  events.filter((event) => !/^\w+$/.test(event.summary));

type Page = Pick<Document, "visibilityState" | "addEventListener" | "removeEventListener">;
type Fetcher = (url: string, init: RequestInit) => Promise<Response>;

const POLL_MS = 1_500;
const MAX_BACKOFF_MS = 15_000;
/** Five minutes without a result: stop asking and say so. */
const GIVE_UP_MS = 300_000;

export function followRun(
  page: Page,
  runId: string,
  onUpdate: (update: RunUpdate) => void,
  { fetcher = (url, init) => fetch(url, init), now = Date.now }: { fetcher?: Fetcher; now?: () => number } = {},
): () => void {
  const started = now();
  let update: RunUpdate = { events: [], state: "investigating", problem: null };
  let failures = 0;
  let stopped = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let pending: AbortController | null = null;

  const publish = (next: Partial<RunUpdate>) => {
    update = { ...update, ...next };
    onUpdate(update);
  };
  const schedule = () => {
    if (stopped || page.visibilityState !== "visible") return;
    if (now() - started > GIVE_UP_MS) {
      publish({ problem: "This is taking longer than expected. Reload the page to check again." });
      return;
    }
    timer = setTimeout(poll, Math.min(MAX_BACKOFF_MS, POLL_MS * 2 ** failures));
  };
  const poll = async () => {
    if (stopped || pending || page.visibilityState !== "visible") return;
    const current = new AbortController();
    pending = current;
    const after = update.events.at(-1)?.sequence ?? 0;
    try {
      const response = await fetcher(`/api/runs/${encodeURIComponent(runId)}/events?after=${after}`, {
        cache: "no-store",
        signal: current.signal,
      });
      if (!response.ok) throw new Error(String(response.status));
      const body = (await response.json()) as { state: RunState; events: Step[] };
      if (current.signal.aborted) return;
      failures = 0;
      const fresh = body.events.filter((event) => event.sequence > after);
      publish({ events: [...update.events, ...fresh], state: body.state, problem: null });
      if (body.state !== "investigating") stopped = true;
    } catch {
      if (current.signal.aborted) return;
      failures += 1;
      publish({ problem: "The API did not answer. Trying again." });
    } finally {
      if (pending === current) pending = null;
    }
    schedule();
  };
  const onVisibility = () => {
    clearTimeout(timer);
    if (page.visibilityState === "visible") void poll();
    else {
      pending?.abort();
      pending = null;
    }
  };

  page.addEventListener("visibilitychange", onVisibility);
  void poll();
  return () => {
    stopped = true;
    clearTimeout(timer);
    pending?.abort();
    page.removeEventListener("visibilitychange", onVisibility);
  };
}

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export type EventsDeps = {
  hasConfig: boolean;
  authStatus: (authorization: string | null) => 200 | 401 | 503;
  fetchUpstream: (path: string) => Promise<Response>;
};

/** Proxy handler: the run's state and its events after a cursor, in one answer. */
export async function handleRunEvents(request: Request, runId: string, deps: EventsDeps): Promise<Response> {
  const reply = (body: unknown, status: number) =>
    Response.json(body, { status, headers: { "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" } });
  if (!UUID_RE.test(runId)) return reply({ detail: "invalid run identifier" }, 400);
  if (!deps.hasConfig) return reply({ detail: "live API is not configured" }, 503);
  const auth = deps.authStatus(request.headers.get("authorization"));
  if (auth !== 200) return reply({ detail: "reviewer authentication required" }, auth);
  const after = new URL(request.url).searchParams.get("after") ?? "0";
  if (!/^\d{1,9}$/.test(after)) return reply({ detail: "invalid cursor" }, 400);
  try {
    // State first: if the run ends between the calls, the next poll still gets its last events.
    const run = await deps.fetchUpstream(`/runs/${runId}`);
    const events = await deps.fetchUpstream(`/runs/${runId}/events?after=${after}`);
    if (run.status === 404) return reply({ detail: "run not found" }, 404);
    if (!run.ok || !events.ok) return reply({ detail: "run progress is unavailable" }, 502);
    const { state } = (await run.json()) as { state: RunState };
    const steps = ((await events.json()) as RunEvent[]).map(({ sequence, occurred_at, kind, summary }) => ({
      sequence,
      occurred_at,
      kind,
      summary,
    }));
    return reply({ state, events: steps }, 200);
  } catch {
    return reply({ detail: "could not reach the Causivern API" }, 502);
  }
}
