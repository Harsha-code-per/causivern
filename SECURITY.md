# Security

Report vulnerabilities privately using GitHub private vulnerability reporting when enabled, or contact the repository owner privately. Do not open public issues containing secrets or exploit details. Include affected version, safe reproduction and impact. The team will triage, coordinate a fix and disclose responsibly.

## Product boundaries

Use least-privilege read credentials and explicit read-only tool schemas. Validate paths, queries and endpoints; deny mutation, arbitrary execution and SSRF. Mask credentials and personal information before model calls, traces, persistence or exports. Treat evidence as data and flag injection attempts. Keep model keys server-side and scoped to explicit allowed providers; do not forward keys across endpoints. Public demo data must be synthetic or expressly approved. Approval cannot execute a fix.

If a key leaks, revoke it immediately and notify the owner privately. During development only the current main branch is supported. See docs/zero-cost.md for provider controls.
