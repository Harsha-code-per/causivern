import test from "node:test";
import assert from "node:assert/strict";
import { startHeartbeat, type Beat } from "./heartbeat.ts";

function setup(visible = true) {
  let listener: (() => void) | null = null;
  let clock = 0;
  const signals: AbortSignal[] = [];
  const answers: ((beat: Beat) => void)[] = [];
  const beats: Beat[] = [];
  const page = {
    visibilityState: (visible ? "visible" : "hidden") as DocumentVisibilityState,
    addEventListener: (_: string, fn: () => void) => { listener = fn; },
    removeEventListener: () => { listener = null; },
  };
  const beat = startHeartbeat(
    page as unknown as Document,
    (signal) => {
      signals.push(signal);
      return new Promise((resolve) => answers.push(resolve));
    },
    (b) => beats.push(b),
    () => clock,
  );
  return {
    beat, signals, answers, beats,
    listening: () => listener !== null,
    advance: (ms: number) => { clock += ms; },
    show: (state: DocumentVisibilityState) => { page.visibilityState = state; listener?.(); },
  };
}
const settle = () => new Promise((resolve) => setImmediate(resolve));

test("an idle, visible page checks once and never again on its own", async (t) => {
  t.mock.timers.enable({ apis: ["setInterval", "setTimeout"] });
  const s = setup();
  s.answers[0]({ ok: true, latencyMs: 12 });
  await settle();
  t.mock.timers.tick(3_600_000);
  assert.equal(s.signals.length, 1);
  assert.deepEqual(s.beats, [{ ok: true, latencyMs: 12 }]);
});

test("a hidden page makes no request, and hiding aborts one in flight", async () => {
  const hidden = setup(false);
  assert.equal(hidden.signals.length, 0);
  const s = setup();
  s.show("hidden");
  assert.equal(s.signals[0].aborted, true);
  s.answers[0]({ ok: true, latencyMs: 1 });
  await settle();
  assert.deepEqual(s.beats, []);
});

test("returning checks again only when the last answer is old", async () => {
  const s = setup();
  s.answers[0]({ ok: true, latencyMs: 1 });
  await settle();
  s.show("hidden");
  s.advance(5_000);
  s.show("visible");
  assert.equal(s.signals.length, 1);
  s.advance(60_000);
  s.show("visible");
  assert.equal(s.signals.length, 2);
});

test("a manual check works, and unmounting aborts and stops listening", async () => {
  const s = setup();
  s.answers[0]({ ok: false, latencyMs: null });
  await settle();
  s.beat.check();
  assert.equal(s.signals.length, 2);
  s.beat.stop();
  assert.equal(s.signals[1].aborted, true);
  assert.equal(s.listening(), false);
});
