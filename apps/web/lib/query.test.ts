import assert from "node:assert/strict";
import test from "node:test";
import { readQuery } from "./query.ts";

const read = (params: Record<string, string>) => readQuery(Promise.resolve(params));

test("an unknown status filter is ignored instead of hiding every incident", async () => {
  assert.equal((await read({ state: "approved" })).state, "approved");
  for (const state of ["nonsense", "toString", ""]) assert.equal((await read({ state })).state, undefined);
});

test("a malformed offset falls back to the first page", async () => {
  assert.equal((await read({ offset: "20" })).offset, 20);
  for (const offset of ["-1", "1e9", "x"]) assert.equal((await read({ offset })).offset, 0);
});
