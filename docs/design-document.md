# Causivern Design Document (≤ 4 Pages)

Evidence-driven incident intelligence for the Shaastra 2027 FedEx Hackathon. Investigated systems remain strictly read-only at every stage, including after human approval.

## 1. Problem and Principles

On-call engineers face noisy alerts across pipelines, schemas, SQL transforms, cloud services, identity, infrastructure, upstream APIs, source data, and application code. Causivern turns raw incident bundles into verified causal diagnoses, proposed-only remediations, and auditable human review packages.

Non-negotiable design rules:
- **Read-only always:** No execution tools, arbitrary shell, unrestricted SQL, or outbound URL fetches.
- **Zero-cost local operation:** CPU-only local stack with no paid infrastructure, paid models, or silent paid fallback.
- **Evidence-grounded claims:** Every claim, causal link, hypothesis citation, timeline entry, dependency edge, and recommendation references retrieved, redacted evidence IDs validated by Pydantic v2 contracts.
- **Honest uncertainty:** Ambiguous or contradicted hypotheses trigger abstention. Incomplete or withheld evidence produces a partial result; low-confidence candidate locations can remain visible with missing evidence.
- **Untrusted evidence:** Instruction-like text is flagged and excluded from causal evidence. Recognized credential, email and phone patterns are masked before model calls, persistence, traces or exports. Source-specific classification is required for other sensitive content.

## 2. Architecture

```mermaid
flowchart TB
    subgraph read["1. Read"]
        direction LR
        A["Incident export<br/>folder, zip or JSON"] --> B["Normalizer and<br/>BundleAdapter"] --> C["Three read-only tools<br/>mask, cap and hash"] --> D["Group alerts, severity,<br/>nine playbooks"]
    end
    subgraph think["2. Diagnose"]
        direction LR
        E["Model: explanations<br/>and searches"] --> F["Model: diagnosis<br/>with quotes"] --> G["Code: is every quote<br/>in its record?"] --> H["Timeline, impact,<br/>confidence"]
        G -->|"no: one retry"| F
    end
    subgraph fix["3. Fix and decide"]
        direction LR
        I["Model: patch, reason,<br/>risks, rollback"] --> J["Code: are the old lines<br/>in the records?"] --> M["Model writes a guard,<br/>code proves it"] --> K["Approval package<br/>and trace"] --> L["A person approves,<br/>rejects or asks for more"]
        J -->|"no: one retry"| I
    end
    read --> think --> fix
```

Workspace boundaries:
- `packages/contracts`: Frozen Pydantic v2 models generating `schema/v1.json`, `schema/openapi.v1.json`, and TypeScript types (`apps/web/lib/contracts.generated.ts`).
- `packages/connectors`: `normalize.py` (turns an unfamiliar folder, zip or JSON export into the v1 bundle), `BundleAdapter` (up to 10 MiB, 1,000 signals, 10,000 records, Decimal precision preserved) and `ReadOnlyEvidenceTools` (`list_records`, `read_record`, `search` with source allowlists, 4,000-char caps, SHA-256 hashes, and prompt-injection flagging).
- `packages/agent`: model reasoning loop with verified quotes (`reasoner.py`), fix step (`fixer.py`), patch check (`patch_check.py`), guard writer and guard engine (`guard_writer.py`, `guard.py`), command line (`python -m causivern_agent INCIDENT`), detection/grouping/severity (`detect.py`), timeline/dependency blast radius (`timeline.py`), 9 generic failure playbooks + `unknown` fallback (`playbooks.py`), bounded investigation + refutation search (`investigation.py`), review state machine (`review.py`), Markdown renderer (`render.py`), defense-in-depth redaction (`redaction.py`), zero-cost multi-provider gateway/pool (`model_gateway.py`, `model_pool.py`, `budget.py`), and encrypted BYOK vault (`byok.py`).
- `apps/api`: Authenticated Run API (`main.py`), owner-only SQLite store with HMAC conflict fingerprints (`storage.py`), standalone BYOK settings router (`settings_api.py`), and self-service accounts with one private workspace each (`accounts.py`).
- `apps/web`: Next.js site with a public demo of recorded runs, and a workspace for signed-in accounts. API credentials stay on the server.
- `evaluations`: Synthetic bundle generator (`generate.py`), evaluator-only labels, offline runner (`run_offline.py`), and secret-scanning scorer (`score.py`).

## 3. Investigation, Security and Review Workflow

1. **Ingest & sanitize:** Bundles are validated, sanitized (including nested credential fields and sensitive identifiers), fingerprinted with precision-preserving canonical JSON + HMAC, and stored as owner-only (`0o600`) records.
2. **Bounded read & trust filter:** Paged read-only tool calls respect `allowed_sources` and `max_tool_calls` (default 20). Prompt-injection candidates are kept visible as data and excluded from cause/refutation evidence.
3. **Classify, match & refute:** Signals within 15 minutes are grouped. Nine generic playbooks cover all official failure classes with an `unknown` fallback; alerts never count as causes. After a complete read, generic refutation phrases search for contradicting evidence within component and time bounds. Credibly contradicted or unverified leading classes force abstention and escalation.
4. **Timeline & blast radius:** Clock-conflicting records (observed after retrieval) are excluded from the timeline. Dependency links come from declared `depends_on` data and from links the model reads out of the records. Code keeps a proposed link only when a quoted record names both components, or when records from both name the same topic, table or job. The blast radius starts at the proven cause and reports cycles and undeclared links as explicit limits.
5. **Reason with a model, trust only what code can check:** The model lists competing hypotheses and the searches that could prove or refute each. Causivern runs those searches with the read-only tools. The model then diagnoses, and must quote the record behind every claim. Code confirms that each quote exists in the cited record; it cannot judge whether a sentence says more than its quote, so every claim keeps its records beside it for the reviewer. Claims that fail are dropped, and the model gets one retry with the exact problems. No verified cause, or confidence below 0.5, means the cause is withheld. If no model answers, the playbook result stands and the package says so.
   Confidence is capped at 0.65 when a quoted record speaks against the cause, and a symptom is not accepted as a cause.
6. **Write the fix:** Only a proven cause gets a fix. A separate model step sees the most relevant records at their full retrieved length, up to 4,000 characters each, and returns the action, exact location, reason, risks, validation, rollback and an optional patch.
7. **Check the patch:** Code compares every removed and unchanged line of the patch with the retrieved records. `supported` means all of them were found, `unsupported` means one was not, and `not_checked` means there was nothing to compare. An unsupported patch goes back once, then is dropped with a note. The check cannot prove that the new lines are right.
8. **Leave a guard:** An investigation explains the last failure; a guard stops the next one. A model picks one of seven general check types and fills in its parts from the records. Code then runs the check on the incident's own versions: it must stop the version that failed, and let through the version before the change and the version with the fix. Only then is it `proven`. If a record is missing it is `partly_proven` and says which. If it stops a working version it is never shown. A guard is plain code: it runs before a release, in milliseconds, with no model. See [guards](guards.md).
9. **Human review gate:** `ReviewStore` supports `approve` (complete or false-alarm only), `reject`, and `request_investigation` (capped at 3 revisions) with stale-revision checks (`409`), idempotency-key replay, secret-free feedback enforcement, and immutable prior snapshots. The package carries `approval_status` and every review with reviewer, time and reason, and always says that nothing was applied. The guard is accepted or declined apart from the fix, and a person installs it. JSON and escaped Markdown (`GET /runs/{id}/package.md`) derive from the same validated contract.

## 4. Data Sources and Extension

**Inputs.** Ten kinds of evidence: alerts, logs, metrics, execution history, configuration, changes, code, source data, past incidents and metadata. They arrive as a folder, a zip or a JSON export, from the command line, the web upload or `POST /incidents`. The records can come from any platform; there is no direct connector to a live one yet. A JSON file with a top-level `schema_version` is read as Causivern's own bundle format, so it must follow that format.

**Adding a failure class** takes four steps and no redesign: add the name to `FailureClass` and run `pnpm contracts:generate`; add one `Playbook` (signs to look for, guidance for the model, a generic fix); add the phrases that would refute it to `REFUTATIONS`; and add one synthetic scenario. The loop, the review flow and the pages read the registry. An incident that fits no class still gets the full investigation, under `unknown`.

## 5. Zero-Cost Model Portability and Evaluation

The OpenAI-compatible gateway supports explicit profiles for NVIDIA NIM, AMD/Fireworks, Groq, Gemini, OpenRouter (`:free` variants with zero price ceilings), and admin-allowlisted compatible endpoints. Before any outbound call, `ModelGateway` enforces SSRF protections (HTTPS, DNS resolution pinning, no redirects/proxies/compressed responses), explicit `free_access_confirmed` and `external_redacted_data_approved` flags, conservative token/call/time budgets, and per-account rate/daily quotas. Credentials stored via the BYOK vault use AES-256-GCM bound to `(workspace_id, provider, key_version, endpoint)` and are never returned or logged.

**Measured on incidents other models wrote** (free models, live, first try): the root component was right in `32/36`: `15/17` on the first set, and `17/19` on a second set written after the code was frozen. The playbooks alone get `10/37`. Later runs, not blind, gave 15 to 18 of 18 and `15/19`.

**Measured guards** (second set, 17 real incidents): `10/17` got a guard, `5` of them proven on every version. On versions they had never seen, guards stopped `16/30` new forms of the failure and let `14/20` harmless edits through.

**Measured fixes** (16 of those incidents, scored by code against expected fixes the product never sees): run 7 averages `0.94` of eight checks, against `0.70` before the fix step. The right place is named in `16/16` and the needed change is present in `12/16`. Most of the gain is the added reason and patch check. No person has rated the fixes yet. On harder variations (missing, noisy, contradicting and hostile evidence) `10/12` runs behaved as they should. All runs and misses are in the [evaluation report](evaluation-report.md), and ten full runs with traces are in [evidence](evidence/).

**Measured offline baseline** (full table in [evaluation-report.md](evaluation-report.md)): across 15 synthetic scenarios, `15/15` packages validate against v1 contracts, `40/40` claims cite retrieved evidence, incident/class/root-cause/abstention accuracy are `1.00`, secret leaks are `0`, there are no failed cases, and the offline median latency through the orchestrator is `2.6 ms`.

## 6. Known Limitations

- All incidents are synthetic. The 15 offline scenarios were written alongside the playbooks, so they are a regression check. The 37 live ones were written by other models, not by an organizer.
- Code proves that a quoted record exists and says what is quoted. It cannot prove that the record is sufficient; that judgement is the model's and then the reviewer's. The same holds for a ruled-out explanation: code proves the quoted record, not that it rules the idea out. An idea can be ruled out on thin evidence, and a model can guess where it should say "not sure" (`two-candidates-abstain`).
- Failure classes overlap: a permission change made in Terraform can fairly be identity, cloud service or configuration. The component is the more reliable answer.
- Live results depend on which free models answer that day. CI stays deterministic and credential-free.
- Local durability uses SQLite; the scoped multi-worker API supports workspace-scoped WAL storage (#47) and hosted PostgreSQL (#87). Long runs continue in the background of the API process, two at a time; there is no separate job queue.
- Dependency links read from records show what the records mention, not a full map of the platform. Without a model, only declared `depends_on` links are used.
- A guard watches one place for one kind of failure, and some kinds compare text only. Many incidents hold no record from before the change, so their guards are only partly proven.
- Without a model, refutation matching is literal and generic.
