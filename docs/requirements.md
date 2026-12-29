# Competition requirements

Sources: [Official problem statement](https://drive.google.com/file/d/1zMcrrlJPmnJHIwrPxnXK0j-un_eGJeUq/view), [Unstop listing](https://api.unstop.com/hackathons/shaastra-fedex-hackathon-2027-iit-madras-1866058). Shared ChatGPT conversation remains unavailable; incorporate when provided.

Level 1 delivers detection, investigation and RCA. Level 2 adds recommendations and review. The final on January 5, 2027 uses a new problem statement and a new project, so it is outside this repository.

| Responsibility | Required results |
|---|---|
| Observe | Incident vs false alarm, related alerts, class, severity, SLA/business impact, first affected component |
| Investigate | Multiple hypotheses, confirming/refuting evidence, dependencies, timeline, tool and loop trace |
| Diagnose | Symptom, root cause, location, causal chain, evidence references, confidence, missing evidence |
| Recommend | Minimal proposed change, repository/file/config location where relevant, risk, impact, validation and rollback |
| Review | JSON and human view, approve/reject/request investigation, terminal decision or bounded new investigation |

Cover pipeline failures, schema/contracts, SQL/transforms, GCP degradation/config, identity/network, infrastructure/config, API/dependencies/rate limits, data quality/source data, and framework/application defects. Generic fallback handles new classes.

Strict constraints: read-only source systems, no mutation even after approval, no hard-coded incident answers, actual evidence for all RCA claims, reusable playbooks, untrusted evidence handling, data masking, honest uncertainty, bounded time/cost, reproducible configuration, original work and compatible licenses.

Deliverables: working source with one-command setup and arbitrary incident bundle support; JSON and readable packages for practice/evaluation incidents; design document up to four pages; exported audit traces; live demo; model/version/prompts/seeds/config and usage declaration. Level 1 submission also includes presentation link.

Internal gates: 100% claim citation integrity, zero unauthorized writes and tested secret leaks, all nine classes covered, >=90% root cause accuracy on held-out labeled scenarios, median <2 minutes and 15-minute hard deadline, 100% schema validity. Targets are provisional until benchmarked; publish sample sizes and failures.
