// Unit tests for live run progress helpers and proxy handlers (#85).
import test from "node:test";
import assert from "node:assert/strict";
import {
  buildAnnouncement,
  deriveStepStatuses,
  handleRunEventsProxy,
  handleRunStateProxy,
  mergeEvents,
  shouldContinuePolling,
  validateAfterCursor,
  type ProgressEvent,
} from "./run-progress.ts";

const RUN_ID = "11111111-2222-3333-4444-555555555555";

function ev(sequence: number, kind: string, summary: string): ProgressEvent {
  return {
    run_id: RUN_ID,
    sequence,
    occurred_at: "2026-12-21T10:00:00Z",
    kind,
    summary,
  };
}

test("validateAfterCursor accepts non-negative integers and rejects bad values", () => {
  assert.deepEqual(validateAfterCursor(null), { ok: true, after: 0, query: "" });
  assert.deepEqual(validateAfterCursor("4"), { ok: true, after: 4, query: "?after=4" });
  assert.equal(validateAfterCursor("-1").ok, false);
  assert.equal(validateAfterCursor("1&x=2").ok, false);
  assert.equal(validateAfterCursor("abc").ok, false);
});

test("mergeEvents deduplicates by sequence, sorts ascending, and advances cursor", () => {
  const first = [ev(2, "tool", "read logs"), ev(1, "state", "investigating")];
  const merged1 = mergeEvents([], first);
  assert.equal(merged1.cursor, 2);
  assert.deepEqual(
    merged1.events.map((e) => e.sequence),
    [1, 2],
  );
  const merged2 = mergeEvents(merged1.events, [
    ev(2, "tool", "read logs"),
    ev(3, "diagnosis", "complete"),
  ]);
  assert.equal(merged2.cursor, 3);
  assert.equal(merged2.events.length, 3);
});

test("deriveStepStatuses never marks steps done before API events arrive", () => {
  const initial = deriveStepStatuses([], "investigating");
  assert.deepEqual(initial, {
    observe: "active",
    investigate: "pending",
    model_synthesis: "pending",
    finalize: "pending",
  });

  const mid = deriveStepStatuses(
    [ev(1, "state", "investigating"), ev(2, "tool", "searched logs")],
    "investigating",
  );
  assert.equal(mid.observe, "done");
  assert.equal(mid.investigate, "active");
  assert.equal(mid.model_synthesis, "pending");
  assert.equal(mid.finalize, "pending");

  const partial = deriveStepStatuses(
    [
      ev(1, "state", "investigating"),
      ev(2, "diagnosis", "partial"),
      ev(3, "budget", "Free model pool unavailable; returning partial result without paid fallback"),
      ev(4, "state", "Finalized validated package and trace"),
    ],
    "awaiting_review",
  );
  assert.equal(partial.model_synthesis, "partial");
  assert.equal(partial.finalize, "partial");
});

test("shouldContinuePolling stops on final state, hidden page, error, or max attempts", () => {
  assert.equal(
    shouldContinuePolling({ runState: "investigating", hidden: false, failed: false, attempts: 0 }),
    true,
  );
  assert.equal(
    shouldContinuePolling({ runState: "awaiting_review", hidden: false, failed: false, attempts: 0 }),
    false,
  );
  assert.equal(
    shouldContinuePolling({ runState: "failed", hidden: false, failed: false, attempts: 0 }),
    false,
  );
  assert.equal(
    shouldContinuePolling({ runState: "investigating", hidden: true, failed: false, attempts: 0 }),
    false,
  );
  assert.equal(
    shouldContinuePolling({ runState: "investigating", hidden: false, failed: true, attempts: 0 }),
    false,
  );
  assert.equal(
    shouldContinuePolling({ runState: "investigating", hidden: false, failed: false, attempts: 60 }),
    false,
  );
});

test("buildAnnouncement suppresses repeated announcements across unchanged polls", () => {
  const first = buildAnnouncement("", "investigating", [ev(1, "state", "investigating")]);
  assert.ok(first.message);
  const unchanged = buildAnnouncement(first.signature, "investigating", [
    ev(1, "state", "investigating"),
  ]);
  assert.equal(unchanged.message, null);
  const advanced = buildAnnouncement(unchanged.signature, "awaiting_review", [
    ev(1, "state", "investigating"),
    ev(2, "state", "awaiting_review"),
  ]);
  assert.ok(advanced.message?.includes("awaiting review"));
});

test("proxy handlers validate auth, IDs, cursors, and set no-store headers", async () => {
  const seen: string[] = [];
  const deps = {
    hasConfig: true,
    authStatus: () => 200 as const,
    fetchUpstream: async (path: string) => {
      seen.push(path);
      return new Response(path.includes("events") ? "[]" : JSON.stringify({ id: RUN_ID }), {
        status: 200,
      });
    },
  };

  assert.equal(
    (await handleRunStateProxy(new Request("http://127.0.0.1/api/runs/bad"), "bad", deps)).status,
    400,
  );
  assert.equal(
    (
      await handleRunEventsProxy(
        new Request(`http://127.0.0.1/api/runs/${RUN_ID}/events?after=-2`),
        RUN_ID,
        deps,
      )
    ).status,
    400,
  );
  assert.equal(
    (
      await handleRunStateProxy(new Request(`http://127.0.0.1/api/runs/${RUN_ID}`), RUN_ID, {
        ...deps,
        authStatus: () => 401,
      })
    ).status,
    401,
  );

  const eventsRes = await handleRunEventsProxy(
    new Request(`http://127.0.0.1/api/runs/${RUN_ID}/events?after=3`),
    RUN_ID,
    deps,
  );
  assert.equal(eventsRes.status, 200);
  assert.equal(eventsRes.headers.get("cache-control"), "no-store");
  assert.deepEqual(seen, [`/runs/${RUN_ID}/events?after=3`]);

  const badArr = await handleRunEventsProxy(
    new Request(`http://127.0.0.1/api/runs/${RUN_ID}/events`),
    RUN_ID,
    { ...deps, fetchUpstream: async () => new Response('{"not":"array"}') },
  );
  assert.equal(badArr.status, 502);
});
