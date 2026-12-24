// The API token is sent only over HTTPS, loopback, or the private Compose network (#95).
import test from "node:test";
import assert from "node:assert/strict";
import { getApiConfig } from "./api.ts";

function configFor(url: string, compose = false) {
  const saved = { url: process.env.CAUSIVERN_API_URL, token: process.env.CAUSIVERN_API_TOKEN, compose: process.env.CAUSIVERN_COMPOSE_NETWORK };
  process.env.CAUSIVERN_API_URL = url;
  process.env.CAUSIVERN_API_TOKEN = "test-token-not-real";
  process.env.CAUSIVERN_COMPOSE_NETWORK = compose ? "1" : "0";
  try {
    return getApiConfig();
  } finally {
    for (const [key, value] of [["CAUSIVERN_API_URL", saved.url], ["CAUSIVERN_API_TOKEN", saved.token], ["CAUSIVERN_COMPOSE_NETWORK", saved.compose]] as const) {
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
  ]) {
    assert.ok(configFor(url), url);
  }
  assert.equal(configFor("http://api:8000/", true)?.baseUrl, "http://api:8000");
  assert.equal(configFor("http://api:8000"), null);
  assert.equal(configFor("http://api:9000", true), null);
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
