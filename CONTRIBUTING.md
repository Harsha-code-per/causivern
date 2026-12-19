# Contributing

1. Pick an unassigned issue, assign yourself or comment to claim it and check dependencies.
2. Sync main and create `feat/<issue>-short-name` or `fix/<issue>-short-name`.
3. Read AGENTS.md and the relevant contracts. Discuss breaking changes on the issue.
4. Implement acceptance criteria, run the affected checks, update docs and open a PR with `Refs #<issue>`.
5. Request review. Address feedback and keep checks passing. Harsha-code-per alone merges via squash PR, directly or through an explicitly authorized agent.
6. After merging, the owner or authorized agent reconciles every linked issue. Coordinate edits with the owner and reread the latest checklist before updating verified acceptance criteria, recording remaining work and closing fully completed issues.
7. Keep commits focused. Never share keys, real data, or secrets in issues, PRs or agent prompts.

Development is open to all four collaborators; there are no fixed assignments. Blocked work should state the dependency in its issue. Review others' work and maintain reproducible verification. Application setup commands will be added by the foundation issue. Bootstrap checks run with `python3 scripts/check_docs.py`.

## Review process

Every PR is reviewed against its issue, full changes, integration behavior and actual check results. The reviewing agent records findings and verification in the PR. Resolve blocking defects before approval. The same standard applies to agent-authored PRs. Harsha-code-per is the sole reviewer. Teammate PRs require the owner's review; owner-authored PRs receive the same verification recorded in the PR and use the owner-only PR review bypass because GitHub prohibits self-approval. Only the owner account performs merges, directly or through an explicitly authorized agent.

Report defects, failing checks and merge conflicts directly on the PR with actionable reproduction and expected behavior. The author resolves them, pushes the correction and reruns checks. Reviewers verify the updated head and close discussions after the fix is confirmed. The owner or explicitly authorized agent merges only after blocking findings and conflicts are resolved and required checks pass.
