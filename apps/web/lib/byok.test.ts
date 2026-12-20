// Pure unit tests for BYOK settings helpers (#33).
import test from "node:test";
import assert from "node:assert/strict";
import {
  PROVIDERS,
  formatErrorDetail,
  isValidProvider,
  quotaPercent,
} from "./byok-shared.ts";

test("isValidProvider accepts only approved provider ids", () => {
  for (const id of PROVIDERS) {
    assert.equal(isValidProvider(id), true);
  }
  assert.equal(isValidProvider("openai"), false);
  assert.equal(isValidProvider("../groq"), false);
  assert.equal(isValidProvider(""), false);
});

test("quotaPercent bounds output cleanly", () => {
  assert.equal(quotaPercent(0, 100), 0);
  assert.equal(quotaPercent(50, 100), 50);
  assert.equal(quotaPercent(150, 100), 100);
  assert.equal(quotaPercent(5, null), 0);
  assert.equal(quotaPercent(5, 0), 0);
});

test("formatErrorDetail handles string and structured FastAPI errors safely", () => {
  assert.equal(formatErrorDetail({ detail: "unsupported provider" }, "fallback"), "unsupported provider");
  assert.equal(
    formatErrorDetail({ detail: { error: "env_reference_not_allowed" } }, "fallback"),
    "env reference not allowed",
  );
  assert.equal(formatErrorDetail(null, "fallback"), "fallback");
});
