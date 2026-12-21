import assert from "node:assert/strict";
import test from "node:test";
import { chromium } from "playwright";

// Run against a local authenticated server on 127.0.0.1.
// Verifies 200% zoom/reflow (640px and 320px CSS widths), reduced motion,
// semantic landmarks, duplicate IDs, form labels, and visible keyboard focus.
const VIEWPORTS = [
  { name: "desktop-1440", width: 1440, height: 900 },
  { name: "zoom-200-1280", width: 640, height: 360 },
  { name: "wcag-reflow-320", width: 320, height: 640 },
];

test("reviewer and settings pages pass 200% zoom reflow and baseline a11y checks", async () => {
  const url = new URL(process.env.CAUSIVERN_TEST_WEB_URL ?? "http://127.0.0.1:3000");
  assert.equal(url.hostname, "127.0.0.1");
  const password = process.env.CAUSIVERN_TEST_WEB_TOKEN;
  assert.ok(password, "CAUSIVERN_TEST_WEB_TOKEN is required");

  const browser = await chromium.launch({
    executablePath: process.env.CAUSIVERN_TEST_CHROMIUM || undefined,
  });
  try {
    const context = await browser.newContext({
      httpCredentials: { username: "reviewer", password },
      reducedMotion: "reduce",
    });
    const page = await context.newPage();

    for (const route of ["/", "/settings"]) {
      for (const vp of VIEWPORTS) {
        await page.setViewportSize({ width: vp.width, height: vp.height });
        const response = await page.goto(new URL(route, url).href, {
          waitUntil: "networkidle",
        });
        assert.equal(
          response?.status(),
          200,
          `${route} at ${vp.name} returned ${response?.status()}`
        );

        const audit = await page.evaluate(() => {
          const overflowX = document.documentElement.scrollWidth - window.innerWidth;
          const h1Count = document.querySelectorAll("h1").length;
          const mainCount = document.querySelectorAll("main").length;
          const navWithoutName = [...document.querySelectorAll("nav")]
            .filter(
              (el) =>
                !el.getAttribute("aria-label")?.trim() &&
                !el.getAttribute("aria-labelledby")?.trim()
            )
            .map((el) => el.outerHTML.slice(0, 80));

          const ids = new Map();
          const duplicateIds = [];
          for (const el of document.querySelectorAll("[id]")) {
            const id = el.id;
            if (!id) continue;
            ids.set(id, (ids.get(id) ?? 0) + 1);
            if (ids.get(id) === 2) duplicateIds.push(id);
          }

          const unlabeledControls = [
            ...document.querySelectorAll("input, textarea, select"),
          ]
            .filter((el) => {
              if (el.type === "hidden") return false;
              const style = getComputedStyle(el);
              if (style.display === "none" || style.visibility === "hidden") {
                return false;
              }
              const hasLabel = el.labels && el.labels.length > 0;
              const hasAria =
                Boolean(el.getAttribute("aria-label")?.trim()) ||
                Boolean(el.getAttribute("aria-labelledby")?.trim());
              return !hasLabel && !hasAria;
            })
            .map((el) => el.outerHTML.slice(0, 80));

          const missingAlt = [...document.querySelectorAll("img")]
            .filter((img) => !img.hasAttribute("alt"))
            .map((img) => img.outerHTML.slice(0, 80));

          const longTransitions = [...document.querySelectorAll("*")]
            .filter((el) => {
              const s = getComputedStyle(el);
              const maxDur = (raw) =>
                Math.max(
                  0,
                  ...raw.split(",").map((part) => {
                    const v = parseFloat(part) || 0;
                    return part.trim().endsWith("ms") ? v / 1000 : v;
                  })
                );
              return (
                maxDur(s.transitionDuration) > 0.05 ||
                maxDur(s.animationDuration) > 0.05
              );
            })
            .slice(0, 3)
            .map((el) => el.tagName.toLowerCase());

          return {
            overflowX,
            h1Count,
            mainCount,
            navWithoutName,
            duplicateIds,
            unlabeledControls,
            missingAlt,
            longTransitions,
            reducedMotionMatched: matchMedia("(prefers-reduced-motion: reduce)").matches,
          };
        });

        assert.ok(
          audit.overflowX <= 1,
          `${route} at ${vp.name} overflows horizontally by ${audit.overflowX}px`
        );
        assert.equal(audit.h1Count, 1, `${route} at ${vp.name}: expected 1 h1`);
        assert.ok(audit.mainCount >= 1, `${route} at ${vp.name}: missing <main>`);
        assert.deepEqual(
          audit.navWithoutName,
          [],
          `${route} at ${vp.name}: <nav> missing accessible name`
        );
        assert.deepEqual(
          audit.duplicateIds,
          [],
          `${route} at ${vp.name}: duplicate IDs found`
        );
        assert.deepEqual(
          audit.unlabeledControls,
          [],
          `${route} at ${vp.name}: unlabeled form controls`
        );
        assert.deepEqual(
          audit.missingAlt,
          [],
          `${route} at ${vp.name}: <img> missing alt`
        );
        assert.equal(audit.reducedMotionMatched, true);
        assert.deepEqual(
          audit.longTransitions,
          [],
          `${route} at ${vp.name}: non-reduced motion durations detected`
        );
      }

      // Keyboard focus visibility check on first Tab stop.
      await page.setViewportSize({ width: 1440, height: 900 });
      await page.goto(new URL(route, url).href, { waitUntil: "networkidle" });
      await page.keyboard.press("Tab");
      const focusCheck = await page.evaluate(() => {
        const active = document.activeElement;
        if (!active || active === document.body) {
          return { focused: false, tag: "body", indicator: false };
        }
        const style = getComputedStyle(active);
        const hasOutline =
          style.outlineStyle !== "none" && parseFloat(style.outlineWidth) > 0;
        const hasShadow = style.boxShadow !== "none";
        return {
          focused: true,
          tag: active.tagName.toLowerCase(),
          text: (active.textContent ?? "").trim().slice(0, 40),
          indicator: hasOutline || hasShadow,
        };
      });
      assert.equal(focusCheck.focused, true, `${route}: Tab did not focus an element`);
      assert.equal(
        focusCheck.indicator,
        true,
        `${route}: first Tab target (${focusCheck.tag}) lacks visible focus indicator`
      );
    }
  } finally {
    await browser.close();
  }
});
