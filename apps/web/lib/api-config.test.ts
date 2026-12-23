// The API token is sent only over HTTPS, loopback, or the private Compose network (#95).
import test from "node:test";
import assert from "node:assert/strict";
import { getApiConfig } from "./api.ts";

function configFor(url: string) {
  const saved = { url: process.env.CAUSIVERN_API_URL, token: process.env.CAUSIVERN_API_TOKEN };
  process.env.CAUSIVERN_API_URL = url;
  process.env.CAUSIVERN_API_TOKEN = "test-token-not-real";
  try {
    return getApiConfig();
  } finally {
    for (const [key, value] of [["CAUSIVERN_API_URL", saved.url], ["CAUSIVERN_API_TOKEN", saved.token]] as const) {
      if (value === undefined) delete process.env[key];
      else process.env[key] = value;
    }
  }
}

test("accepts HTTPS, loopback HTTP and the Compose api service", () => {
  for (const url of [
    "https://causivern-api.example.org",
    "http://127.0.0.1:8000",
    "http://localhost:8000",
    "http://api:8000",
  ]) {
    assert.ok(configFor(url), url);
  }
  assert.equal(configFor("http://api:8000/")?.baseUrl, "http://api:8000");
});

test("rejects plain HTTP to any other host and URLs carrying credentials or queries", () => {
  for (const url of [
    "http://api.example.org:8000",
    "http://api-proxy:8000",
    "http://10.0.0.5:8000",
    "https://user:pass@causivern-api.example.org",
    "https://causivern-api.example.org/?x=1",
    "ftp://api:8000",
    "not a url",
  ]) {
    assert.equal(configFor(url), null, url);
  }
});
