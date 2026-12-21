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
      // Scope the reviewer token to the local server so redirects or
      // subresources on other origins never receive it.
      httpCredentials: { username: "reviewer", password, origin: url.origin },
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
          const text = (el) => (el?.textContent ?? "").replace(/\s+/g, " ").trim();
          // Resolve the name a screen reader would announce: labelledby
          // references must exist and carry text; labels must not be empty.
          const accessibleName = (el) => {
            const ids = el.getAttribute("aria-labelledby")?.trim();
            if (ids) {
              return ids
                .split(/\s+/)
                .map((id) => text(document.getElementById(id)))
                .join(" ")
                .trim();
            }
            const aria = el.getAttribute("aria-label")?.trim();
            if (aria) return aria;
            const labels = [...(el.labels ?? [])].map(text).join(" ").trim();
            if (labels) return labels;
            if (el.tagName === "BUTTON") return text(el) || el.getAttribute("title")?.trim() || "";
            return el.getAttribute("title")?.trim() ?? "";
          };
          const visible = (el) => {
            const style = getComputedStyle(el);
            return style.display !== "none" && style.visibility !== "hidden" && el.getClientRects().length > 0;
          };

          // Compare against the usable width (no scrollbar gutter) and look for
          // visible elements that extend past it, so overflow clipped by
          // `overflow-x: hidden` on html/body still fails. Content inside an
          // intentional horizontal scroll container is allowed.
          const usableWidth = document.documentElement.clientWidth;
          const inScroller = (el) => {
            for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
              if (/(auto|scroll)/.test(getComputedStyle(p).overflowX)) return true;
            }
            return false;
          };
          const clipped = [...document.body.querySelectorAll("*")]
            .filter((el) => visible(el) && !inScroller(el))
            .filter((el) => {
              const r = el.getBoundingClientRect();
              return r.width > 0 && (r.right > usableWidth + 1 || r.left < -1);
            })
            .slice(0, 3)
            .map((el) => el.outerHTML.slice(0, 80));
          const overflowX = Math.max(
            document.documentElement.scrollWidth,
            document.body.scrollWidth
          ) - usableWidth;

          const h1s = document.querySelectorAll("h1");
          const mains = document.querySelectorAll("main");
          const main = mains[0];
          const mainHasContent = Boolean(main && text(main).length > 0);
          const h1InMain = Boolean(main && h1s.length === 1 && main.contains(h1s[0]));
          const navWithoutName = [...document.querySelectorAll("nav")]
            .filter((el) => !accessibleName(el))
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
            ...document.querySelectorAll("input, textarea, select, button"),
          ]
            .filter((el) => el.type !== "hidden" && visible(el) && !accessibleName(el))
            .map((el) => el.outerHTML.slice(0, 80));

          const missingAlt = [...document.querySelectorAll("img")]
            .filter((img) => !img.hasAttribute("alt"))
            .map((img) => img.outerHTML.slice(0, 80));

          const maxDur = (raw) =>
            Math.max(
              0,
              ...raw.split(",").map((part) => {
                const v = parseFloat(part) || 0;
                return part.trim().endsWith("ms") ? v / 1000 : v;
              })
            );
          const moves = (s) =>
            maxDur(s.transitionDuration) > 0.05 ||
            (s.animationName !== "none" && maxDur(s.animationDuration) > 0.05);
          // Pseudo-elements carry their own motion, so check them too.
          const longTransitions = [...document.querySelectorAll("*")]
            .flatMap((el) =>
              [null, "::before", "::after"]
                .filter((pseudo) => moves(getComputedStyle(el, pseudo)))
                .map((pseudo) => el.tagName.toLowerCase() + (pseudo ?? ""))
            )
            .slice(0, 3);

          return {
            overflowX,
            clipped,
            h1Count: h1s.length,
            mainCount: mains.length,
            mainHasContent,
            h1InMain,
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
        assert.deepEqual(
          audit.clipped,
          [],
          `${route} at ${vp.name}: content extends past the viewport`
        );
        assert.equal(audit.h1Count, 1, `${route} at ${vp.name}: expected 1 h1`);
        assert.equal(audit.mainCount, 1, `${route} at ${vp.name}: expected 1 <main>`);
        assert.ok(audit.mainHasContent, `${route} at ${vp.name}: <main> is empty`);
        assert.ok(audit.h1InMain, `${route} at ${vp.name}: <h1> is outside <main>`);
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
          `${route} at ${vp.name}: controls without an accessible name`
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
        // An indicator counts only if it is painted (non-zero width, not
        // transparent) and differs from the element's unfocused look.
        const transparent = (color) =>
          color === "transparent" || /rgba\([^)]*,\s*0\)$/.test(color);
        const snapshot = () => {
          const s = getComputedStyle(active);
          const outline =
            s.outlineStyle !== "none" &&
            parseFloat(s.outlineWidth) > 0 &&
            !transparent(s.outlineColor)
              ? `${s.outlineStyle} ${s.outlineWidth} ${s.outlineColor}`
              : "";
          // A shadow counts only if some layer has a visible color.
          const shadowColors = s.boxShadow.match(/rgba?\([^)]*\)/g) ?? [];
          const shadow =
            s.boxShadow !== "none" && shadowColors.some((c) => !transparent(c))
              ? s.boxShadow
              : "";
          return { outline, shadow };
        };
        // The indicator must not be clipped: the element has to sit inside the
        // viewport and inside every ancestor that clips its overflow.
        const rect = active.getBoundingClientRect();
        const within = (outer) =>
          rect.left >= outer.left - 1 &&
          rect.top >= outer.top - 1 &&
          rect.right <= outer.right + 1 &&
          rect.bottom <= outer.bottom + 1;
        let unclipped =
          rect.width > 0 &&
          rect.height > 0 &&
          within({ left: 0, top: 0, right: innerWidth, bottom: innerHeight });
        for (let el = active.parentElement; el && unclipped; el = el.parentElement) {
          const o = getComputedStyle(el);
          if (o.overflow !== "visible" || o.clipPath !== "none") {
            unclipped = within(el.getBoundingClientRect());
          }
        }
        const focused = snapshot();
        active.blur();
        const blurred = snapshot();
        active.focus({ focusVisible: true });
        const visibleChange =
          (focused.outline && focused.outline !== blurred.outline) ||
          (focused.shadow && focused.shadow !== blurred.shadow);
        return {
          focused: true,
          tag: active.tagName.toLowerCase(),
          text: (active.textContent ?? "").trim().slice(0, 40),
          indicator: Boolean(visibleChange) && unclipped,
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
