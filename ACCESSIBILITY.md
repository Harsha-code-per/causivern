# Accessibility

Target WCAG 2.2 AA. Build semantic landmarks, keyboard-operable controls, visible focus, accessible names, sufficient contrast, reduced motion and responsive layouts. Status and confidence must use text as well as color. Graphs need a keyboard-accessible textual causal chain and evidence list. Announce investigation updates without stealing focus. Approval controls must clearly communicate consequences and errors.

Verify keyboard-only use, screen-reader labels, 200% zoom, mobile and desktop widths, and automated accessibility checks. Record findings in PRs; file accessibility defects as issues. This is a target until verified.

## Provider settings keyboard regression

With a local isolated scoped API, a temporary vault, and synthetic Groq and Gemini credentials configured, start the authenticated web server. Install the optional Chromium browser with `pnpm --filter @causivern/web exec playwright install chromium`, or set `CAUSIVERN_TEST_CHROMIUM` to an existing executable. Run:

```bash
CAUSIVERN_TEST_WEB_URL=http://127.0.0.1:3000 \
CAUSIVERN_TEST_WEB_TOKEN="$CAUSIVERN_WEB_ACCESS_TOKEN" \
pnpm --filter @causivern/web test:browser
```

The regression checks confirmation labels and descriptions, per-card Escape handling, cancel/focus restoration and mobile overflow. Every confirmation is cancelled. It uses synthetic local state and makes no provider calls. Manual assistive-technology verification remains a separate check.

The same command runs `e2e/zoom-and-a11y.test.mjs`, which loads the public pages, the workspace and `/settings` at 1440×900, 640×360 (200% zoom of 1280×720) and 320×640 (WCAG 1.4.10 reflow). It fails on horizontal overflow or content clipped past the usable viewport width, anything other than one `<main>` containing the single `<h1>`, `<nav>` landmarks or controls (including buttons) without a resolvable accessible name, duplicate IDs, images without `alt`, transitions or animations over 50 ms (pseudo-elements included) under reduced motion, and a first Tab stop whose focus indicator is invisible or identical to its unfocused style. The operator password is scoped to the local origin. It needs only the local web access token: in fixture mode no API or provider credentials are required.

Manual assistive-technology verification remains a separate check.

The zoom/reflow browser test also supports a local credential-free fixture server. Start the fixture web server, omit CAUSIVERN_TEST_WEB_TOKEN, and run only the zoom test:

```bash
CAUSIVERN_TEST_WEB_URL=http://127.0.0.1:3000 pnpm --filter @causivern/web exec node --test e2e/zoom-and-a11y.test.mjs
```

The shared browser command above requires the seeded authenticated workspace.

`e2e/account.test.mjs` signs up, runs an incident, decides and signs out. It needs a live API and creates a throwaway account.
