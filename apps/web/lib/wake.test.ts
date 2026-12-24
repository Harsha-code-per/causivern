import assert from "node:assert/strict";
import test, { type TestContext } from "node:test";
import { startWake, type WakeState } from "./wake.ts";

const settle = () => new Promise((resolve) => setImmediate(resolve));

function setup(t: TestContext, answers: ("waking" | "ready" | "sample" | "throws")[], visible = true) {
  t.mock.timers.enable({ apis: ["setTimeout", "Date"] });
  let listener = () => {};
  const seen = { asked: 0, states: [] as WakeState[] };
  const page = {
    visibilityState: (visible ? "visible" : "hidden") as DocumentVisibilityState,
    addEventListener: (_: string, fn: () => void) => { listener = fn; },
    removeEventListener: () => { listener = () => {}; },
  };
  const stop = startWake(
    page as unknown as Document,
    async () => {
      const answer = answers[Math.min(seen.asked++, answers.length - 1)];
      if (answer === "throws") throw new Error("network");
      return answer;
    },
    (state) => seen.states.push(state),
  );
  return {
    seen,
    stop,
    pass: async (ms: number) => { t.mock.timers.tick(ms); await settle(); },
    show: async (state: DocumentVisibilityState) => { page.visibilityState = state; listener(); await settle(); },
  };
}

test("it asks until the host answers, then never again, so the host can sleep", async (t) => {
  const s = setup(t, ["waking", "throws", "ready"]);
  await settle();
  await s.pass(4_000);
  await s.pass(4_000);
  assert.deepEqual(s.seen.states, ["waking", "waking", "ready"]);
  for (let i = 0; i < 20; i++) await s.pass(60_000);
  assert.equal(s.seen.asked, 3);
});

test("it gives up after two minutes instead of asking forever", async (t) => {
  const s = setup(t, ["waking"]);
  await settle();
  for (let i = 0; i < 60; i++) await s.pass(4_000);
  assert.equal(s.seen.states.at(-1), "down");
  assert.equal(s.seen.asked, 31);
});

test("a hidden page asks nothing, and a late return wakes the host again", async (t) => {
  const s = setup(t, ["ready"], false);
  await settle();
  assert.equal(s.seen.asked, 0);
  await s.show("visible");
  assert.equal(s.seen.asked, 1);
  await s.show("hidden");
  await s.show("visible");
  assert.equal(s.seen.asked, 1);
  await s.show("hidden");
  await s.pass(15 * 60_000);
  await s.show("visible");
  assert.equal(s.seen.asked, 2);
  s.stop();
});
