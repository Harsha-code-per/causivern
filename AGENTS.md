# Causivern development instructions

Read README.md, docs/requirements.md, docs/architecture.md, docs/zero-cost.md and your assigned issue before editing. Check existing PRs and shared contracts. Every implementation change belongs to a GitHub issue. Anyone may claim unassigned work. Coordinate contract changes in the issue before implementing them. Keep PRs focused, cite the issue, update affected documentation, and report actual checks. Only Harsha-code-per merges main through PRs, directly or through an explicitly authorized agent operating under that account.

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

Every PR, including agent-authored work, requires the same review standard. The reviewing agent reads the issue, full diff and relevant callers, checks correctness and acceptance criteria, runs appropriate tests and integration checks, inspects CI, and reports exact results. Verify security boundaries, regression risks and UI behavior where relevant. Request changes for unresolved defects or missing critical verification. Approve only when evidence supports readiness. Harsha-code-per is the sole reviewer and merge authority. For teammate-authored PRs, review and approve using the owner account after successful verification. For owner-authored PRs, record the same verification in the PR; GitHub prohibits self-approval, so the owner may use the PR-only review bypass. An agent may merge through the owner account when explicitly authorized by the owner. Mandatory CI, resolved discussions, squash merges and conflict resolution apply to every PR.

Report every discovered defect, failed check, merge conflict or unresolved dependency in the PR with severity, affected behavior, reproduction and a concrete fix. Authors must resolve blocking findings and conflicts, push the fixes, and rerun relevant verification. Review the updated head and resolve discussions only after verifying the fix. Merge is permitted only when conflicts, blocking findings and required checks are resolved; the owner or explicitly authorized agent performs the merge through the owner account.

### Issue completion after merge

After each merged PR, the owner or authorized agent checks every linked issue against its acceptance criteria. Update verified checklist items, link the merged PR and actual verification, and record remaining work and dependencies. Close an issue only when its full acceptance criteria are satisfied and verified. Use `Refs #issue` in PRs so issues remain open until the owner confirms completion after merge. Coordinate issue updates through the owner, reconcile one linked issue at a time, and reread its latest checklist before editing to preserve other verified progress. For a blocked or rejected PR, record the issue status and blocking dependency without marking unverified work complete.

### Automated review feedback

CodeRabbit and Sourcery supplement the owner review on their free public-repository plans. After opening or updating a PR, allow their reviews to complete, inspect findings against the current diff and verify actionable corrections with relevant tests. Resolve valid findings; explain disputed suggestions with evidence in the PR. Record unavailable reviews or exhausted free quotas and continue the owner's independent verification. AI review output is advisory evidence; only the owner account approves or merges. Keep paid upgrades, auto-merge and automated source changes disabled.

Integration verification (2026-12-18, [PR #27](https://github.com/Harsha-code-per/causivern/pull/27)): both bot accounts posted automatically and registered checks for the PR. Sourcery completed its first review and raised a documentation finding. CodeRabbit began its review and posted a progress comment. GitHub's three active rulesets allow only the owner to bypass the review and update restrictions; neither bot has a bypass. The repository is public and qualifies for both vendors' advertised free public-repository reviews. Account-level subscription settings and remaining quotas are visible only in the vendors' dashboards and were not independently verified; the owner should keep free plans selected. See PR #27 for final check results and findings.
