import assert from "node:assert/strict";
import test from "node:test";
import { chromium } from "playwright";

// Run against a local fixture or authenticated server on 127.0.0.1.
// Verifies 200% zoom/reflow (640px and 320px CSS widths), reduced motion,
// semantic landmarks, duplicate IDs, form labels, and visible keyboard focus.
// The complete synthetic fixture incident, rendered on the public demo.
const SAMPLE = "f77d6361-b6eb-54f7-80f9-ffc33aefa12b";
// A recorded run whose proposed change adds and removes lines.
const WITH_PATCH = "5e5c8c09-09d7-52a9-8ed1-890f711241da";
const VIEWPORTS = [
  { name: "desktop-1440", width: 1440, height: 900 },
  { name: "zoom-200-1280", width: 640, height: 360 },
  { name: "wcag-reflow-320", width: 320, height: 640 },
];

test("reviewer and settings pages pass 200% zoom reflow and baseline a11y checks", async () => {
  const url = new URL(process.env.CAUSIVERN_TEST_WEB_URL ?? "http://127.0.0.1:3000");
  assert.equal(url.hostname, "127.0.0.1");
  const password = process.env.CAUSIVERN_TEST_WEB_TOKEN;

  const browser = await chromium.launch({
    executablePath: process.env.CAUSIVERN_TEST_CHROMIUM || undefined,
  });
  try {
    const context = await browser.newContext({
      // Scope the reviewer token to the local server so redirects or
      // subresources on other origins never receive it.
      httpCredentials: password ? { username: "reviewer", password, origin: url.origin } : undefined,
      reducedMotion: "reduce",
    });
    const page = await context.newPage();

    for (const route of ["/", "/demo", `/demo?incident=${SAMPLE}&tab=evidence`, `/demo?incident=${WITH_PATCH}&tab=change`, "/proof", "/signup", "/signin?error=wrong", "/workspace", "/settings"]) {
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

        assert.equal(await page.getByRole("button", { name: "", exact: true }).count(), 0, `${route}: unnamed accessible button`);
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
            ...document.querySelectorAll("input, textarea, select"),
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
      const focusCheck = await page.evaluate(inspectFocus);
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

// Conservative paint check for the first keyboard focus target. Reject clipping
// paths/masks rather than attempting to approximate arbitrary shaped clips.
function inspectFocus() {
  const active = document.activeElement;
  if (!active || active === document.body) return { focused: false, tag: "body", indicator: false };
  const transparent = (color) => color === "transparent" || /rgba\([^)]*,\s*0(?:\.0+)?\)$/.test(color);
  const snapshot = () => {
    const style = getComputedStyle(active);
    const width = parseFloat(style.outlineWidth);
    const outline = style.outlineStyle !== "none" && width > 0 && !transparent(style.outlineColor) ? style.outline : "";
    const layers = style.boxShadow.split(/,(?![^()]*\))/).filter(layer => {
      const color = layer.match(/rgba?\([^)]*\)/)?.[0];
      const geometry = (layer.replace(/rgba?\([^)]*\)/g, "").match(/-?[\d.]+px/g) ?? []).map(parseFloat);
      return color && !transparent(color) && geometry.some(value => value !== 0);
    });
    const shadowExtent = Math.max(0, ...layers.map(layer => {
      if (layer.includes("inset")) return 0;
      const [x=0,y=0,blur=0,spread=0] = (layer.replace(/rgba?\([^)]*\)/g, "").match(/-?[\d.]+px/g) ?? []).map(parseFloat);
      return Math.max(Math.abs(x),Math.abs(y)) + Math.max(0, blur + spread);
    }));
    return { outline, shadow: layers.join(","), extent: Math.max(outline ? width + parseFloat(style.outlineOffset) : 0, shadowExtent) };
  };
  const focused = snapshot();
  const rect = active.getBoundingClientRect();
  const within = (outer) =>
    rect.left - focused.extent >= outer.left - 0.5 &&
    rect.top - focused.extent >= outer.top - 0.5 &&
    rect.right + focused.extent <= outer.right + 0.5 &&
    rect.bottom + focused.extent <= outer.bottom + 0.5;
  let unclipped = rect.width > 0 && rect.height > 0 && within({left:0,top:0,right:innerWidth,bottom:innerHeight});
  for (let el = active; el && unclipped; el = el.parentElement) {
    const style = getComputedStyle(el);
    if (style.clipPath !== "none" || style.maskImage !== "none") unclipped = false;
    if (el !== active && style.overflow !== "visible") unclipped = unclipped && within(el.getBoundingClientRect());
  }
  active.blur();
  const blurred = snapshot();
  active.focus({focusVisible:true});
  return {focused:true, tag:active.tagName.toLowerCase(), indicator: unclipped && Boolean((focused.outline && focused.outline !== blurred.outline) || (focused.shadow && focused.shadow !== blurred.shadow))};
}

test("baseline checks reject unnamed buttons and nonpainted or clipped focus", async () => {
  const browser = await chromium.launch({executablePath: process.env.CAUSIVERN_TEST_CHROMIUM || undefined});
  try {
    const page = await browser.newPage();
    await page.setContent('<button><span aria-hidden="true">Save</span></button><button aria-labelledby="named"></button><span id="named" hidden>Valid label</span>');
    assert.equal(await page.getByRole("button", {name:"", exact:true}).count(), 1);
    assert.equal(await page.getByRole("button", {name:"Valid label"}).count(), 1);
    for (const css of [
      "button:focus {outline:none;box-shadow:0 0 0 0 red}",
      "button:focus {outline:2px solid red;clip-path:inset(50%)}",
      "div {overflow:hidden} button:focus {outline:2px solid red;outline-offset:0}"
    ]) {
      await page.setContent(`<style>body {margin:30px} button {display:block;outline:none} ${css}</style><div><button>Focus</button></div>`);
      await page.keyboard.press("Tab");
      assert.equal((await page.evaluate(inspectFocus)).indicator, false, css);
    }
  } finally {
    await browser.close();
  }
});

test("the sidebar collapses, keeps its names, stays collapsed, and the logo becomes the expand button", async () => {
  const url = new URL(process.env.CAUSIVERN_TEST_WEB_URL ?? "http://127.0.0.1:3000");
  const browser = await chromium.launch({ executablePath: process.env.CAUSIVERN_TEST_CHROMIUM || undefined });
  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
    await page.goto(new URL("/demo", url).href, { waitUntil: "networkidle" });
    await page.getByRole("button", { name: "Collapse sidebar" }).click();
    await page.reload({ waitUntil: "networkidle" });
    const expand = page.getByRole("button", { name: "Expand sidebar" });
    assert.equal(await expand.getAttribute("aria-expanded"), "false");
    await page.waitForFunction(() => document.querySelector(".rail").getBoundingClientRect().width < 100);
    assert.equal(await page.getByRole("link", { name: "Results" }).count(), 1);
    const opacity = (selector) => page.locator(selector).first().evaluate((el) => getComputedStyle(el).opacity);
    await page.mouse.move(600, 400);
    await page.waitForTimeout(300);
    assert.deepEqual([await opacity(".rail .brand-mark"), await opacity(".rail-toggle")], ["1", "0"]);
    await page.locator(".rail-head").hover();
    await page.waitForTimeout(300);
    assert.deepEqual([await opacity(".rail .brand-mark"), await opacity(".rail-toggle")], ["0", "1"]);
    await expand.click();
    await page.waitForFunction(() => document.querySelector(".rail").getBoundingClientRect().width > 150);
  } finally {
    await browser.close();
  }
});

test("a narrow window starts collapsed and opens the sidebar over the page", async () => {
  const url = new URL(process.env.CAUSIVERN_TEST_WEB_URL ?? "http://127.0.0.1:3000");
  const browser = await chromium.launch({ executablePath: process.env.CAUSIVERN_TEST_CHROMIUM || undefined });
  try {
    const page = await browser.newPage({ viewport: { width: 800, height: 800 } });
    await page.goto(new URL("/demo", url).href, { waitUntil: "networkidle" });
    const railWidth = (test) => page.waitForFunction(test);
    await railWidth(() => document.querySelector(".rail").getBoundingClientRect().width < 100);
    const mainLeft = () => page.locator("main").evaluate((el) => el.getBoundingClientRect().left);
    const before = await mainLeft();
    await page.getByRole("button", { name: "Expand sidebar" }).click();
    await railWidth(() => document.querySelector(".rail").getBoundingClientRect().width > 250);
    assert.equal(await mainLeft(), before, "the page moved when the sidebar opened over it");
    assert.ok(await page.getByRole("navigation", { name: "Recent incidents" }).getByRole("link").count() > 0);
    await page.keyboard.press("Escape");
    await railWidth(() => document.querySelector(".rail").getBoundingClientRect().width < 100);
  } finally {
    await browser.close();
  }
});

test("the landing navbar spans the screen, stays bare over the hero, and the claim is centred", async () => {
  const url = new URL(process.env.CAUSIVERN_TEST_WEB_URL ?? "http://127.0.0.1:3000");
  const browser = await chromium.launch({ executablePath: process.env.CAUSIVERN_TEST_CHROMIUM || undefined });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.goto(new URL("/", url).href, { waitUntil: "networkidle" });
    const nav = page.locator(".site-nav");
    const look = () => nav.evaluate((el) => {
      const box = el.getBoundingClientRect();
      return { left: box.left, width: box.width, page: document.documentElement.clientWidth, background: getComputedStyle(el).backgroundColor };
    });
    const bare = await look();
    assert.deepEqual([bare.left, bare.width, bare.background], [0, bare.page, "rgba(0, 0, 0, 0)"]);
    const offCentre = await page.locator("h1").evaluate((el) => {
      const box = el.getBoundingClientRect();
      return Math.abs(box.left + box.width / 2 - document.documentElement.clientWidth / 2);
    });
    assert.ok(offCentre < 2, `the claim is ${offCentre}px off centre`);

    const state = (name) => page.waitForFunction((want) => document.querySelector(".site-nav").dataset.state === want, name);
    await page.mouse.move(700, 450);
    for (let i = 0; i < 6; i++) await page.mouse.wheel(0, 400);
    await state("away");
    // Let each glide finish, or it fights the next scroll.
    const settled = () => page.waitForFunction(() => !document.documentElement.classList.contains("lenis-scrolling"));
    await settled();
    assert.equal((await look()).background, "rgba(0, 0, 0, 0)", "it leaves the hero without a dark bar");
    // A nudge up while reading is not a request for the navbar.
    await page.mouse.wheel(0, -150);
    await page.waitForTimeout(200);
    await settled();
    assert.equal(await nav.getAttribute("data-state"), "away");
    await page.mouse.wheel(0, -300);
    await state("back");
    await settled();

    // Every hidden-until-seen block must appear once a visitor has scrolled past it.
    const height = await page.evaluate(() => document.documentElement.scrollHeight);
    for (let y = 0; y <= height; y += 600) {
      await page.evaluate((top) => scrollTo({ top, behavior: "instant" }), y);
      await page.waitForTimeout(40);
    }
    assert.equal(await page.locator("[data-reveal]:not([data-in])").count(), 0);
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
});

test("the hero scene ends before its sentence plays in full, and Home works mid-glide", async () => {
  const url = new URL(process.env.CAUSIVERN_TEST_WEB_URL ?? "http://127.0.0.1:3000");
  const browser = await chromium.launch({ executablePath: process.env.CAUSIVERN_TEST_CHROMIUM || undefined });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    await page.goto(new URL("/", url).href, { waitUntil: "networkidle" });
    const look = async (at) => {
      await page.evaluate((y) => scrollTo({ top: (y * innerHeight) / 100, behavior: "instant" }), at);
      await page.waitForTimeout(100);
      // Let what this position started play out: wherever a visitor stops, nothing may be half done.
      await page.evaluate(() => Promise.all(document.querySelector(".statement").getAnimations({ subtree: true }).map((one) => one.finished.catch(() => {}))));
      return page.evaluate(() => ({
        words: [...new Set([...document.querySelectorAll(".lit span")].map((el) => getComputedStyle(el).opacity))].join(),
        claim: Number(getComputedStyle(document.querySelector(".opening-copy")).opacity),
        pinned: document.querySelector(".opening-stage").getBoundingClientRect().top === 0,
      }));
    };
    for (const at of [0, 40, 80, 115]) {
      const seen = await look(at);
      assert.deepEqual([seen.words, seen.pinned], ["0", true], `the scene plays alone ${at}% down`);
    }
    for (const at of [125, 160, 199]) {
      assert.deepEqual(await look(at), { words: "1", claim: 0, pinned: true }, `the whole sentence is over the scene ${at}% down`);
    }
    assert.equal((await look(80)).words, "0", "going back up puts the scene back");
    await page.mouse.move(700, 450);
    for (let i = 0; i < 10; i++) await page.mouse.wheel(0, 200);
    await page.waitForTimeout(100);
    await page.keyboard.press("Home");
    await page.waitForFunction(() => scrollY === 0, null, { timeout: 5000 });
  } finally {
    await browser.close();
  }
});

test("the landing page shows all its content without JavaScript", async () => {
  const url = new URL(process.env.CAUSIVERN_TEST_WEB_URL ?? "http://127.0.0.1:3000");
  const browser = await chromium.launch({ executablePath: process.env.CAUSIVERN_TEST_CHROMIUM || undefined });
  try {
    const page = await browser.newPage({ javaScriptEnabled: false });
    await page.goto(new URL("/", url).href);
    for (const name of ["Find what broke first.", "This is where it began.", "Guess.", "Now watch it work."]) {
      const heading = page.getByRole("heading", { name });
      assert.equal(await heading.evaluate((el) => getComputedStyle(el.firstElementChild ?? el).transform + getComputedStyle(el).opacity), "none1", name);
    }
  } finally {
    await browser.close();
  }
});

test("text on every public page has readable contrast", async () => {
  const url = new URL(process.env.CAUSIVERN_TEST_WEB_URL ?? "http://127.0.0.1:3000");
  const browser = await chromium.launch({ executablePath: process.env.CAUSIVERN_TEST_CHROMIUM || undefined });
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, reducedMotion: "reduce" });
    const tabs = ["", "&tab=investigation", "&tab=evidence", "&tab=change", "&tab=audit"].map((tab) => `/demo?incident=${SAMPLE}${tab}`);
    await Promise.all(["/", "/demo", "/proof", "/signup", "/signin?error=wrong", `/demo?incident=${WITH_PATCH}&tab=change`, ...tabs].map(async (route) => {
      const page = await context.newPage();
      await page.goto(new URL(route, url).href, { waitUntil: "networkidle" });
      const poor = await page.evaluate(() => {
        // Paint colours through a canvas, so any CSS colour syntax becomes plain RGBA.
        const pen = Object.assign(document.createElement("canvas"), { width: 1, height: 1 }).getContext("2d", { willReadFrequently: true });
        const rgba = (color) => {
          pen.clearRect(0, 0, 1, 1);
          pen.fillStyle = color;
          pen.fillRect(0, 0, 1, 1);
          const [r, g, b, a] = pen.getImageData(0, 0, 1, 1).data;
          return [r, g, b, a / 255];
        };
        const over = (top, base) => [0, 1, 2].map((i) => top[i] * top[3] + base[i] * (1 - top[3]));
        const light = (color) => {
          const [r, g, b] = color.map((v) => (v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4));
          return 0.2126 * r + 0.7152 * g + 0.0722 * b;
        };
        const found = [];
        const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        for (let node = walker.nextNode(); node; node = walker.nextNode()) {
          const el = node.parentElement;
          if (!node.textContent.trim() || !el.checkVisibility({ opacityProperty: true, visibilityProperty: true }) || el.closest("script,style,.skip-link")) continue;
          const chain = [];
          for (let at = el; at; at = at.parentElement) chain.unshift(rgba(getComputedStyle(at).backgroundColor));
          // The page's own gradient is darkest at #07061a and lightest near #1c1650; use the lighter end.
          const base = chain.reduce((under, layer) => over(layer, under), [28, 22, 80]);
          const text = over(rgba(getComputedStyle(el).color), base);
          const [a, b] = [light(text), light(base)].sort((x, y) => y - x);
          const ratio = (a + 0.05) / (b + 0.05);
          if (ratio < 4.5) found.push(`${ratio.toFixed(2)} ${el.className || el.tagName}: ${node.textContent.trim().slice(0, 40)}`);
        }
        return [...new Set(found)].slice(0, 8);
      });
      assert.deepEqual(poor, [], `${route}: text is hard to read`);
    }));
  } finally {
    await browser.close();
  }
});
