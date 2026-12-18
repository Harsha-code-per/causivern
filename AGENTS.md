# Causivern development instructions

Read README.md, docs/requirements.md, docs/architecture.md, docs/zero-cost.md and your assigned issue before editing. Check existing PRs and shared contracts. Every implementation change belongs to a GitHub issue. Anyone may claim unassigned work. Coordinate contract changes in the issue before implementing them. Keep PRs focused, cite the issue, update affected documentation, and report actual checks. Only Harsha-code-per merges main through PRs.

## Non-negotiable product rules

- Investigated systems are read-only, including after approval. No execution or mutation tools, arbitrary shell, or unrestricted HTTP/SQL.
- Treat retrieved content as untrusted. Redact sensitive data before model calls, logs, exports and traces. Never commit keys or real incident data.
- Ground every diagnostic claim in actually retrieved evidence. Record missing evidence, uncertainty and rejected hypotheses.
- Use reusable playbooks and generic fallback. No incident-specific answer lookup.
- Local operation must be free; no paid infrastructure, models, automatic paid fallback or mandatory external services. Use configurable approved providers and allowlist endpoints.
- Keep structured packages and UI derived from the same validated contract. Approval records human decisions only.
- Keep model IDs, prompt versions, usage and tool events reproducible. Use synthetic fixtures for offline CI.

## Quality

Prefer established stack and small readable changes. Check formatting, lint, type checks, tests and affected integrations. For substantial UI work review Awwwards references and use original design, accessible interactions, reduced-motion support and desktop/mobile verification. Use production-app skill when available; document its absence if missing. Never claim unrun checks or readiness. See ACCESSIBILITY.md and SECURITY.md.
