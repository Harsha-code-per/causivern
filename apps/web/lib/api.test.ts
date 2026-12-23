// apiFetch must honor both the caller's abort signal and its own timeout (#93).
import test from "node:test";
import assert from "node:assert/strict";
import { apiFetch } from "./api.ts";

const CONFIG = { baseUrl: "http://127.0.0.1:1", token: "test-token-not-real" };

function captureSignal(): { signal: () => AbortSignal; restore: () => void } {
  const original = globalThis.fetch;
  let seen: AbortSignal | undefined;
  globalThis.fetch = (async (_url: unknown, init?: RequestInit) => {
    seen = init?.signal ?? undefined;
    return new Response("{}");
  }) as typeof fetch;
  return {
    signal: () => {
      assert.ok(seen, "fetch received no signal");
      return seen;
    },
    restore: () => {
      globalThis.fetch = original;
    },
  };
}

test("apiFetch aborts the upstream request when the caller aborts", async () => {
  const fake = captureSignal();
  try {
    const caller = new AbortController();
    await apiFetch(CONFIG, "/health", { signal: caller.signal }, 60_000);
    assert.equal(fake.signal().aborted, false);
    caller.abort();
    assert.equal(fake.signal().aborted, true);
  } finally {
    fake.restore();
  }
});

test("apiFetch still times out when the caller passes a signal", async () => {
  const fake = captureSignal();
  try {
    await apiFetch(CONFIG, "/health", { signal: new AbortController().signal }, 1);
    await new Promise((resolve) => setTimeout(resolve, 30));
    assert.equal(fake.signal().aborted, true);
  } finally {
    fake.restore();
  }
});
