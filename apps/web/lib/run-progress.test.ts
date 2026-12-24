import test, { type TestContext } from "node:test";
import assert from "node:assert/strict";
import { followRun, handleRunEvents, readableSteps, type RunUpdate } from "./run-progress.ts";

const RUN = "11111111-1111-4111-8111-111111111111";
const step = (sequence: number) => ({ sequence, occurred_at: "2026-12-20T08:00:00Z", kind: "tool", summary: `step ${sequence}` });
const settle = async () => {
  for (let i = 0; i < 5; i += 1) await new Promise((resolve) => setImmediate(resolve));
};

function follow(t: TestContext, replies: (object | null)[]) {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  let listener: () => void = () => {};
  const page = {
    visibilityState: "visible" as DocumentVisibilityState,
    addEventListener: (_: string, fn: () => void) => { listener = fn; },
    removeEventListener: () => { listener = () => {}; },
  };
  const urls: string[] = [];
  const updates: RunUpdate[] = [];
  let clock = 0;
  const stop = followRun(page as unknown as Document, RUN, (u) => updates.push(u), {
    now: () => clock,
    fetcher: async (url) => {
      urls.push(url);
      const body = replies.shift();
      return body ? Response.json(body) : new Response("", { status: 502 });
    },
  });
  return {
    urls, updates, stop,
    wait: async (ms: number) => { clock += ms; t.mock.timers.tick(ms); await settle(); },
    show: async (state: DocumentVisibilityState) => { page.visibilityState = state; listener(); await settle(); },
  };
}

test("new steps are added from the cursor and polling ends with the run", async (t) => {
  const f = follow(t, [
    { state: "investigating", events: [step(1), step(2)] },
    { state: "awaiting_review", events: [step(3)] },
  ]);
  await settle();
  await f.wait(1_500);
  await f.wait(600_000);
  assert.deepEqual(f.urls.map((url) => url.split("after=")[1]), ["0", "2"]);
  assert.deepEqual(f.updates.at(-1)!.events.map((e) => e.sequence), [1, 2, 3]);
  assert.equal(f.updates.at(-1)!.state, "awaiting_review");
});

test("a hidden page stops polling and resumes when it is seen again", async (t) => {
  const f = follow(t, [{ state: "investigating", events: [] }, { state: "investigating", events: [] }]);
  await settle();
  await f.show("hidden");
  await f.wait(60_000);
  assert.equal(f.urls.length, 1);
  await f.show("visible");
  assert.equal(f.urls.length, 2);
});

test("failures back off, are reported and never end the run", async (t) => {
  const f = follow(t, [null, null]);
  await settle();
  assert.match(f.updates.at(-1)!.problem!, /did not answer/);
  await f.wait(1_500);
  assert.equal(f.urls.length, 1);
  await f.wait(1_500);
  assert.equal(f.urls.length, 2);
  assert.equal(f.updates.at(-1)!.state, "investigating");
});

test("leaving the page stops everything", async (t) => {
  const f = follow(t, [{ state: "investigating", events: [] }]);
  await settle();
  f.stop();
  await f.wait(60_000);
  assert.equal(f.urls.length, 1);
});

const deps = (over = {}) => ({
  hasConfig: true,
  authStatus: () => 200 as const,
  fetchUpstream: async (path: string) =>
    path.endsWith(RUN)
      ? Response.json({ state: "investigating", id: RUN })
      : Response.json([{ ...step(4), run_id: RUN, evidence_ids: ["secret-id"] }]),
  ...over,
});
const get = (query = "", over = {}, run = RUN) => handleRunEvents(new Request(`http://localhost/x${query}`), run, deps(over));

test("the proxy needs a reviewer, a valid run and a numeric cursor", async () => {
  assert.equal((await get("", { authStatus: () => 401 as const })).status, 401);
  assert.equal((await get("", { hasConfig: false })).status, 503);
  assert.equal((await get("", {}, "../secrets")).status, 400);
  assert.equal((await get("?after=1%20or%201")).status, 400);
});

test("the proxy returns only what the page shows", async () => {
  const response = await get("?after=3");
  assert.equal(response.headers.get("cache-control"), "no-store");
  assert.deepEqual(await response.json(), { state: "investigating", events: [step(4)] });
});

test("status words are hidden and sentences are kept", () => {
  const steps = ["partial", "awaiting_review", "read 5 records at offset 0"].map((summary) => ({ summary }));
  assert.deepEqual(readableSteps(steps).map((s) => s.summary), ["read 5 records at offset 0"]);
});
