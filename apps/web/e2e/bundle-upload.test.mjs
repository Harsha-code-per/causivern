import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import test from "node:test";
import { chromium } from "playwright";

// Run against an isolated empty live workspace on 127.0.0.1.
// Uploads the synthetic pipeline-oom bundle through the UI, starts its
// investigation, verifies the RCA renders, and checks 320px reflow.
test("upload synthetic incident bundle and investigate end to end", async () => {
  const url = new URL(process.env.CAUSIVERN_TEST_WEB_URL ?? "http://127.0.0.1:3000");
  assert.equal(url.hostname, "127.0.0.1");
  const password = process.env.CAUSIVERN_TEST_WEB_TOKEN;
  assert.ok(password, "CAUSIVERN_TEST_WEB_TOKEN is required");
  const bundlePath = fileURLToPath(new URL("../../../evaluations/dataset/scenarios/pipeline-oom.json", import.meta.url));

  const browser = await chromium.launch({
    executablePath: process.env.CAUSIVERN_TEST_CHROMIUM || undefined,
  });
  try {
    const page = await browser.newPage({
      httpCredentials: { username: "reviewer", password },
      viewport: { width: 1280, height: 800 },
      reducedMotion: "reduce",
    });
    await page.goto(new URL("/workspace", url).href, { waitUntil: "networkidle" });

    // Empty state should offer labeled bundle upload control.
    const fileInput = page.getByLabel(/Incident bundle/i);
    await fileInput.waitFor();
    await fileInput.setInputFiles(bundlePath);

    await page.getByRole("button", { name: /Upload & investigate/i }).click();

    // Wait for navigation to the investigated incident and live RCA heading.
    await page.waitForURL((u) => u.searchParams.has("incident"), { timeout: 15000 });
    await page.getByRole("heading", { name: /Human review/i }).waitFor({ timeout: 15000 });

    // Check 320px mobile reflow with inbox upload control visible.
    await page.setViewportSize({ width: 320, height: 640 });
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    );
    assert.ok(overflow <= 1, `Horizontal overflow at 320px: ${overflow}px`);
  } finally {
    await browser.close();
  }
});
