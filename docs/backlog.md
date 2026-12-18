# Delivery plan

All issues are claimable by any collaborator. Dependencies indicate sequencing, not ownership. Use GitHub issues for status and acceptance criteria, one focused branch/PR per issue. Commit and push regularly; only owner merges.

| ID | Milestone | Work | Dependencies |
|---|---|---|---|
| M0-01 | Foundation | Monorepo tooling and one-command local setup | — |
| M0-02 | Foundation | Versioned schemas and API contracts | — |
| M0-03 | Foundation | Free provider gateway | M0-01, M0-02 |
| M0-04 | Foundation | CI and test harness | M0-01 |
| M1-01 | Detection | Bundle ingestion and source adapter | M0-02 |
| M1-02 | Detection | Read-only tools and redaction | M0-02 |
| M1-03 | Detection | Detection, grouping and severity | M0-02, M1-01 |
| M1-04 | Detection | Timeline and dependency graph | M1-01 |
| M1-05 | Detection | Agent state and bounded orchestration | M0-03, M0-02 |
| M2-01 | RCA | Playbook registry and nine classes | M1-02, M1-05 |
| M2-02 | RCA | Hypothesis investigation and evidence verification | M1-05, M1-02 |
| M2-03 | RCA | Diagnosis confidence and causal claims | M2-02, M1-04 |
| M2-04 | RCA | Run API and durable event trace | M0-02, M1-05 |
| M2-05 | RCA | Held-out benchmark and adversarial cases | M0-02 |
| M2-06 | RCA | Investigation UI and evidence navigation | M0-02 |
| M2-07 | RCA | Level 1 submission and presentation | M2-01 through M2-06 |
| M3-01 | Approval | Remediation and proposed patch | M2-03 |
| M3-02 | Approval | JSON and readable approval package | M3-01 |
| M3-03 | Approval | Durable human review and revisions | M2-04, M3-02 |
| M3-04 | Approval | Reviewer UI and responsive polish | M2-06, M3-02, M3-03 |
| M4-01 | Release | Security and failure-mode verification | M3-03 |
| M4-02 | Release | Free deployment and offline demo | M0-01, M3-04 |
| M4-03 | Release | Evaluation, usage declaration and design document | M2-05, M3-02 |
| M4-04 | Release | Final demo and rehearsal | M4-01 through M4-03 |

Target internal dates: foundation Dec 19, detection Dec 21, RCA Dec 23, Level 1 submission Dec 24, approval Dec 27, integration Dec 29, release Jan 2, rehearsal Jan 4. Confirm official deadlines and adapt. Plan approved; implementation and verification remain in progress.
