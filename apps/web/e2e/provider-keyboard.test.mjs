import assert from "node:assert/strict";
import test from "node:test";
import { chromium } from "playwright";

// Run only against an isolated local demo workspace with Groq and Gemini
// credentials pre-seeded. This test cancels every deletion confirmation.
test("provider confirmation owns Escape and restores focus", async () => {
  const url = new URL(process.env.CAUSIVERN_TEST_WEB_URL ?? "http://127.0.0.1:3000");
  assert.equal(url.hostname, "127.0.0.1");
  const password = process.env.CAUSIVERN_TEST_WEB_TOKEN;
  assert.ok(password, "CAUSIVERN_TEST_WEB_TOKEN is required");
  const browser = await chromium.launch({
    executablePath: process.env.CAUSIVERN_TEST_CHROMIUM,
  });
  try {
    const page = await browser.newPage({
      httpCredentials: { username: "reviewer", password },
      viewport: { width: 1440, height: 900 },
      reducedMotion: "reduce",
    });
    await page.goto(new URL("/settings", url).href);
    const groq = page.getByRole("article", { name: "Groq", exact: true });
    const gemini = page.getByRole("article", { name: "Google Gemini", exact: true });
    const deleteButton = (card) => card.getByRole("button", { name: "Delete credential" });
    const confirmation = (card) => card.getByRole("button", { name: "Confirm delete" });
    await deleteButton(groq).click();
    assert.equal(await confirmation(groq).evaluate((button) => button === document.activeElement), true);
    const group = groq.getByRole("group", { name: "Confirm deletion of Groq credential" });
    assert.match(await group.ariaSnapshot(), /Confirm delete/);
    const description = await group.getAttribute("aria-describedby");
    assert.match(await page.locator("#" + description).textContent(), /server vault/);
    await deleteButton(gemini).click();
    await confirmation(gemini).focus();
    await page.keyboard.press("Escape");
    await deleteButton(gemini).waitFor();
    assert.equal(await confirmation(groq).count(), 1);
    assert.equal(await deleteButton(gemini).evaluate((button) => button === document.activeElement), true);
    await groq.getByRole("button", { name: "Cancel" }).click();
    await deleteButton(groq).waitFor();
    assert.equal(await deleteButton(groq).evaluate((button) => button === document.activeElement), true);
    await deleteButton(groq).click();
    await page.getByRole("link", { name: "Your incidents", exact: true }).focus();
    await page.keyboard.press("Escape");
    assert.equal(await confirmation(groq).count(), 1);
    await confirmation(groq).focus();
    await page.keyboard.press("Escape");
    await deleteButton(groq).waitFor();
    assert.equal(await deleteButton(groq).evaluate((button) => button === document.activeElement), true);
    await page.setViewportSize({ width: 360, height: 800 });
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  } finally {
    await browser.close();
  }
});
