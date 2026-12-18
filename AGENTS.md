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

## Docker lifecycle

After any development or verification session using Docker, run `docker compose down` for this project's Compose stack and confirm its containers are stopped. Keep named volumes for future sessions. All services must use `restart: "no"` (or Docker's equivalent default); only an explicit team command may start them. Do not stop unrelated containers.

## Pull request reviews

Every PR, including agent-authored work, requires the same review standard. The reviewing agent reads the issue, full diff and relevant callers, checks correctness and acceptance criteria, runs appropriate tests and integration checks, inspects CI, and reports exact results. Verify security boundaries, regression risks and UI behavior where relevant. Request changes for unresolved defects or missing critical verification. Approve only when evidence supports readiness. GitHub requires an independent human/account approval for PRs authored by the authenticated reviewer; record the verification in the PR and ask an eligible teammate to review. The owner alone merges. Never merge on behalf of the team.

Report every discovered defect, failed check, merge conflict or unresolved dependency in the PR with severity, affected behavior, reproduction and a concrete fix. Authors must resolve blocking findings and conflicts, push the fixes, and rerun relevant verification. Review the updated head and resolve discussions only after verifying the fix. Merge is permitted only when conflicts, blocking findings and required checks are resolved; the owner performs the merge.
