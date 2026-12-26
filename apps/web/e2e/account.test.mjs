import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import test from "node:test";
import { chromium } from "playwright";

// Run against a live web app and API on 127.0.0.1. It creates a throwaway account.
test("a visitor signs up, runs a sample, uploads an incident, decides and signs out", async () => {
  const url = new URL(process.env.CAUSIVERN_TEST_WEB_URL ?? "http://127.0.0.1:3000");
  assert.equal(url.hostname, "127.0.0.1");
  const bundle = fileURLToPath(new URL("../../../evaluations/dataset/scenarios/pipeline-oom.json", import.meta.url));
  const browser = await chromium.launch({ executablePath: process.env.CAUSIVERN_TEST_CHROMIUM || undefined });
  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 800 }, reducedMotion: "reduce" });
    const at = (path) => page.goto(new URL(path, url).href, { waitUntil: "networkidle" });
    const email = `${crypto.randomUUID()}@example.test`;
    const fill = async (button) => {
      await page.getByLabel("Email").fill(email);
      await page.getByLabel("Password").fill("correct horse battery");
      await page.getByRole("button", { name: button }).click();
    };

    // The workspace sends a stranger to sign in, never to a browser password box.
    await at("/workspace");
    assert.equal(new URL(page.url()).pathname, "/signin");
    await at("/");
    await page.getByRole("link", { name: "Sign up" }).click();
    await fill("Create account");
    await page.getByRole("heading", { name: "No incidents yet" }).waitFor();

    await page.getByRole("button", { name: "An API refuses our calls" }).click();
    await page.waitForURL((u) => u.searchParams.has("incident"), { timeout: 15000 });
    await page.getByRole("heading", { name: /Human review/i }).waitFor({ timeout: 90000 });

    await page.getByRole("link", { name: "Your incidents" }).click();
    await page.getByLabel(/Incident export/i).setInputFiles(bundle);
    await page.getByRole("button", { name: /Upload & investigate/i }).click();
    await page.waitForURL((u) => u.searchParams.has("incident"), { timeout: 15000 });
    await page.getByRole("heading", { name: /Human review/i }).waitFor({ timeout: 90000 });
    await page.setViewportSize({ width: 320, height: 640 });
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    assert.ok(overflow <= 1, `Horizontal overflow at 320px: ${overflow}px`);

    // A rejection needs a reason. Sending it back opens revision 2 and keeps the feedback.
    await page.getByText("No decision is recorded in this package.").waitFor();
    await page.getByRole("button", { name: "Reject", exact: true }).click();
    await page.getByText("Add a short reason for the rejection.").waitFor();
    await page.getByLabel(/Reviewer notes/).fill("Check the OOMKilled logs");
    await page.getByRole("button", { name: "Request more investigation" }).click();
    await page.getByRole("button", { name: "Start new revision" }).click();
    const record = page.getByRole("region", { name: "Decision record" });
    await record.getByText("Check the OOMKilled logs").waitFor({ timeout: 90000 });

    await page.getByRole("button", { name: "Approve", exact: true }).click();
    await page.getByRole("button", { name: "Confirm approval" }).click();
    await page.getByText(/Decision recorded: Approve diagnosis/).waitFor();
    await record.getByText("Approved").waitFor();
    assert.equal(await record.getByRole("listitem").count(), 2);

    // Reachable on a phone too, and it really ends the session.
    const [cookie] = await page.context().cookies();
    assert.deepEqual([cookie.name, cookie.httpOnly, cookie.sameSite], ["causivern_session", true, "Lax"]);
    await page.getByRole("button", { name: "Sign out" }).click();
    await page.waitForURL(new URL("/", url).href);
    await page.context().addCookies([cookie]);
    await at("/workspace");
    await page.getByText("Your session has ended").waitFor();

    await fill("Sign in");
    await page.waitForURL((u) => u.pathname === "/workspace");
    await page.getByRole("heading", { name: "Incidents", exact: true }).waitFor();
  } finally {
    await browser.close();
  }
});
