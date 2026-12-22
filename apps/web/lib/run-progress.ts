// Pure helpers and injectable proxy handlers for live run progress & events (#85).
// Kept free of Next.js runtime imports so `node --test` can exercise every branch.

const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const CURSOR_RE = /^[0-9]{1,10}$/;

export const POLL_INTERVAL_MS = 1500;
export const MAX_POLL_ATTEMPTS = 60;

export const STEP_ORDER = [
  "observe",
  "investigate",
  "model_synthesis",
  "finalize",
] as const;

export type ProgressStepName = (typeof STEP_ORDER)[number];
export type StepStatus = "pending" | "active" | "done" | "partial";

export type ProgressEvent = {
  run_id: string;
  sequence: number;
  occurred_at: string;
  kind: string;
  summary: string;
};

export type FinalRunState =
  | "awaiting_review"
  | "approved"
  | "rejected"
  | "superseded"
  | "failed";

const FINAL_STATES = new Set<string>([
  "awaiting_review",
  "approved",
  "rejected",
  "superseded",
  "failed",
]);

export function isFinalRunState(state: string): boolean {
  return FINAL_STATES.has(state);
}

export function validateAfterCursor(
  afterParam: string | null,
): { ok: true; after: number; query: string } | { ok: false; detail: string } {
  if (afterParam === null) return { ok: true, after: 0, query: "" };
  if (!CURSOR_RE.test(afterParam)) {
    return { ok: false, detail: "invalid event cursor" };
  }
  const value = Number(afterParam);
  return { ok: true, after: value, query: `?after=${value}` };
}

export function mergeEvents(
  existing: ProgressEvent[],
  incoming: ProgressEvent[],
): { events: ProgressEvent[]; cursor: number } {
  const bySeq = new Map<number, ProgressEvent>();
  for (const ev of existing) bySeq.set(ev.sequence, ev);
  for (const ev of incoming) bySeq.set(ev.sequence, ev);
  const events = [...bySeq.values()].sort((a, b) => a.sequence - b.sequence);
  const cursor = events.length > 0 ? events[events.length - 1].sequence : 0;
  return { events, cursor };
}

export function isBudgetOrPartialEvent(event: ProgressEvent): boolean {
  if (event.kind === "budget") return true;
  const text = event.summary.toLowerCase();
  return (
    text.includes("deadline") ||
    text.includes("budget exhausted") ||
    text.includes("pool unavailable") ||
    text.includes("returning partial") ||
    text.includes("gateway rejected")
  );
}

export function deriveStepStatuses(
  events: ProgressEvent[],
  runState: string,
): Record<ProgressStepName, StepStatus> {
  const status: Record<ProgressStepName, StepStatus> = {
    observe: "pending",
    investigate: "pending",
    model_synthesis: "pending",
    finalize: "pending",
  };

  let sawInvestigating = false;
  let sawInvestigateSignal = false;
  let sawDiagnosis = false;
  let sawSynthesis = false;
  let sawSynthesisPartial = false;
  let sawFinalize = false;
  let sawPartialAny = false;

  for (const ev of events) {
    const text = ev.summary.toLowerCase();
    if (isBudgetOrPartialEvent(ev)) sawPartialAny = true;

    if (ev.kind === "state" && text === "investigating") {
      sawInvestigating = true;
    }
    if (
      ev.kind === "tool" ||
      ev.kind === "hypothesis" ||
      ev.kind === "loop" ||
      ev.kind === "recommendation"
    ) {
      sawInvestigateSignal = true;
    }
    if (ev.kind === "diagnosis") {
      if (text.includes("model synthesis")) {
        sawSynthesis = true;
      } else {
        sawDiagnosis = true;
      }
    }
    if (
      text.includes("offline deterministic mode") ||
      text.includes("unverified model synthesis") ||
      text.includes("model synthesis lacked verified citations")
    ) {
      sawSynthesis = true;
    }
    if (
      text.includes("free model pool unavailable") ||
      text.includes("model budget exhausted") ||
      text.includes("model gateway rejected")
    ) {
      sawSynthesisPartial = true;
    }
    if (
      ev.kind === "state" &&
      (text.includes("finalized validated package") || text === "awaiting_review")
    ) {
      sawFinalize = true;
    }
  }

  // Never report a step as done before the API reports it.
  if (sawInvestigating || sawInvestigateSignal || sawDiagnosis) {
    status.observe = "done";
  } else if (runState === "investigating") {
    status.observe = "active";
  }

  if (sawDiagnosis || sawSynthesis || sawFinalize) {
    status.investigate = sawPartialAny && !sawDiagnosis ? "partial" : "done";
  } else if (sawInvestigateSignal || sawInvestigating) {
    status.investigate = isFinalRunState(runState) ? "partial" : "active";
  }

  if (sawSynthesisPartial) {
    status.model_synthesis = "partial";
  } else if (sawSynthesis) {
    status.model_synthesis = "done";
  } else if (sawDiagnosis && !isFinalRunState(runState)) {
    status.model_synthesis = "active";
  }

  if (sawFinalize) {
    status.finalize = sawPartialAny ? "partial" : "done";
  } else if (runState === "failed") {
    status.finalize = "partial";
  } else if (sawSynthesis || sawSynthesisPartial) {
    status.finalize = isFinalRunState(runState) ? "partial" : "active";
  }

  return status;
}

export function shouldContinuePolling(input: {
  runState: string;
  hidden: boolean;
  failed: boolean;
  attempts: number;
  maxAttempts?: number;
}): boolean {
  const cap = input.maxAttempts ?? MAX_POLL_ATTEMPTS;
  if (isFinalRunState(input.runState)) return false;
  if (input.hidden || input.failed) return false;
  if (input.attempts >= cap) return false;
  return true;
}

export const STEP_LABEL: Record<ProgressStepName, string> = {
  observe: "Observe",
  investigate: "Investigate",
  model_synthesis: "Model synthesis",
  finalize: "Finalize",
};

export function buildAnnouncement(
  previousSignature: string,
  runState: string,
  events: ProgressEvent[],
): { signature: string; message: string | null } {
  const lastSeq = events.length > 0 ? events[events.length - 1].sequence : 0;
  const signature = `${runState}:${lastSeq}`;
  if (signature === previousSignature) {
    return { signature, message: null };
  }
  const latest = events.length > 0 ? events[events.length - 1] : null;
  if (latest) {
    return {
      signature,
      message: `Run status ${runState.replaceAll("_", " ")}. Latest event: ${latest.summary}`,
    };
  }
  return {
    signature,
    message: `Run status ${runState.replaceAll("_", " ")}.`,
  };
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

export type RunProxyDeps = {
  hasConfig: boolean;
  authStatus: (authorization: string | null) => 200 | 401 | 503;
  fetchUpstream: (path: string) => Promise<Response>;
};

export async function handleRunStateProxy(
  request: Request,
  runId: string,
  deps: RunProxyDeps,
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
  try {
    const upstream = await deps.fetchUpstream(`/runs/${encodeURIComponent(runId)}`);
    if (!upstream.ok) {
      return noStoreJson({ detail: "run state unavailable" }, upstream.status);
    }
    const text = await upstream.text();
    JSON.parse(text);
    return new Response(text, {
      status: 200,
      headers: {
        "Content-Type": "application/json; charset=utf-8",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
      },
    });
  } catch (err) {
    if (err instanceof SyntaxError) {
      return noStoreJson({ detail: "run state response was invalid JSON" }, 502);
    }
    return noStoreJson({ detail: "could not reach the Causivern API" }, 502);
  }
}

export async function handleRunEventsProxy(
  request: Request,
  runId: string,
  deps: RunProxyDeps,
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
  const cursor = validateAfterCursor(url.searchParams.get("after"));
  if (!cursor.ok) {
    return noStoreJson({ detail: cursor.detail }, 400);
  }
  try {
    const upstream = await deps.fetchUpstream(
      `/runs/${encodeURIComponent(runId)}/events${cursor.query}`,
    );
    if (!upstream.ok) {
      return noStoreJson({ detail: "run events unavailable" }, upstream.status);
    }
    const text = await upstream.text();
    const parsed: unknown = JSON.parse(text);
    if (!Array.isArray(parsed)) {
      return noStoreJson({ detail: "run events response was invalid" }, 502);
    }
    return new Response(text, {
      status: 200,
      headers: {
        "Content-Type": "application/json; charset=utf-8",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
      },
    });
  } catch (err) {
    if (err instanceof SyntaxError) {
      return noStoreJson({ detail: "run events response was invalid JSON" }, 502);
    }
    return noStoreJson({ detail: "could not reach the Causivern API" }, 502);
  }
}
