# Causivern

**Find what broke first, and stop it from breaking again.** Causivern traces a data-platform incident back to the change that started it and shows the record behind every step. Then it leaves a guard: a small check, proven on the incident's own records, that stops the same kind of failure next time. A person decides what happens next.

[![Quality](https://github.com/Harsha-code-per/causivern/actions/workflows/quality.yml/badge.svg)](https://github.com/Harsha-code-per/causivern/actions/workflows/quality.yml)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache_2.0-blue.svg)](LICENSE)

[Live site](https://causivern.vercel.app) | [Video, 5 min 48 s](https://drive.google.com/file/d/1XbePSc-RWpRxFQg5wtdY1WBYX-qiTdiZ/view) | [Presentation](https://drive.google.com/file/d/1ZnIetctB1zVTdMOwoIK0qj48nnoUp5XJ/view) | [Demo, no account](https://causivern.vercel.app/demo) | [Create a free account](https://causivern.vercel.app/signup) | [Recorded investigations](docs/evidence/README.md) | [Design document](docs/design-document.md) | [Evaluation report](docs/evaluation-report.md) | [Usage declaration](docs/usage-declaration.md)

![The Causivern landing page](docs/screenshots/landing.webp)

Built by team **Unexpectedly_Qualifd** for the Shaastra 2027 FedEx Hackathon at IIT Madras.

## The problem

When a data pipeline breaks, the alert usually fires far from the cause. In one incident in this repository, Airflow reports stale shipment quotes at 08:45. Airflow is fine. The cause is a config change 93 minutes earlier, in another service, that cut an API limit from 5000 requests a minute to 60.

Causivern read the ten records, tested three explanations and [named that change in 27 seconds](docs/evidence/api-rate-limit/package.md), using free models.

## Try it in a minute

- **Watch it:** the [demonstration video](https://drive.google.com/file/d/1XbePSc-RWpRxFQg5wtdY1WBYX-qiTdiZ/view) follows one incident from the alert to the approved report, then breaks a pipeline twice and shows the guard stopping the second failure.
- **See how it works:** open the [demo](https://causivern.vercel.app/demo). It replays real investigations and needs no account.
- **Use it yourself:** [create a free account](https://causivern.vercel.app/signup) with an email and a password. You get a private workspace, three sample incidents to run live, and an upload for your own (a zip or any JSON file). Use data you are allowed to share.

It is built for the data engineer on call. [Who it is for and how it sustains itself](docs/product.md).

## Results

**On incidents it had never seen, Causivern named the right component in 32 of 36 first tries.** Other AI models wrote two sets from the problem statement alone. They never saw our code. Causivern had to name the exact component where each incident began, or recognise a false alarm.

| First try | Right component | Right failure class | Playbooks only, right component |
|---|---:|---:|---:|
| First set | 15 of 17 | 8 of 17 | 5 of 18 |
| Second set, written after the code was frozen | **17 of 19** | 10 of 19 | 5 of 19 |

**Do the guards work?** On the second set, 10 of 17 real incidents got a guard, 5 of them proven on every version. Every guard stops the failure it was written for. Then another model wrote new versions the guards had never seen: they stopped 16 of 30 new forms of the failure, and let 14 of 20 harmless edits through. A second run of the same set, not blind, got 15 of 19 components and 9 of 17 guards. [Every miss, and why](docs/evaluation-report.md#guards).

**All runs of the first set.** We used it to find and fix bugs, so only run 1 is blind:

| Run | Right component | Right failure class | Confident and wrong | Median time |
|---|---:|---:|---:|---:|
| Playbooks only, no model | 5 of 18 | 5 of 18 | 1 | under 1 s |
| Live run 1, first encounter | 15 of 17 | 8 of 17 | 1 | 21 s |
| Live run 2 | 15 of 18 | 8 of 18 | 1 | 23 s |
| Live run 3 | **18 of 18** | **12 of 18** | **0** | 11 s |
| Live run 4, also states impact and links | 16 of 18 | 10 of 18 | 1 | 24 s |
| Live run 5, before the fix step | 17 of 18 | 8 of 18 | 1 | 14 s |
| Live run 6, with the fix step | 16 of 18 | 11 of 18 | 1 | 67 s |
| **Live run 7, before guards were added** | **17 of 18** | **11 of 18** | 1 | 31 s |

A difference of one or two cases between runs is normal variation. Run 1 has 17 cases because one had not been written yet. All seven cost nothing. [How this was measured](docs/evaluation-report.md).

**The proposed fixes** were scored on the 16 incidents that need one, by code, against expected fixes the product never sees:

| Check | Run 5, before the fix step | Run 7 |
|---|---:|---:|
| Right place | 13 of 16 | 16 of 16 |
| Contains the needed change | 12 of 16 | 12 of 16 |
| Patch checked against the records, or none needed | 0 of 16 | 13 of 16 |
| Gives a reason | 0 of 16 | 16 of 16 |
| False alarms left without a patch | 1 of 2 | 2 of 2 |

No person has rated these fixes yet.

## Quick start

It is tested on Linux and needs no GPU. You need [uv](https://docs.astral.sh/uv/) and Python 3.12 to 3.14. No account, key or network access is needed after the install.

```bash
uv sync --frozen
uv run python -m causivern_agent evaluations/dataset/scenarios/pipeline-oom.json --out result
```

```text
Outcome      complete
Class        pipeline
Root cause   A pipeline task failed or was killed in orders-extract
Location     orders-extract
Confidence   0.70
Proposed fix Raise the memory limit of orders-extract or reduce its batch size, then rerun the failed batch
Evidence     [log] extract_orders exited 137 (OOMKilled, limit 2Gi)
Evidence     [execution] run 88 status FAILED at task extract_orders
Nothing was changed. A person must approve the proposal.
```

It writes `package.md` to read, `package.json` for machines, and `trace.json` with every step.

**Use your own incident.** Give it a folder of logs, configs and exports, a zip, or any JSON file. No special format is needed. Tested exports include Airflow task logs and task-instance JSON, dbt `run_results.json` and `manifest.json`, Google Cloud Logging JSON with nested `protoPayload`/`jsonPayload`, Kubernetes events and deployment YAML, `git log -p` patches and GitHub commit JSON, Terraform plan output, and Prometheus/Alertmanager alert JSON, alone or in a mixed zip. Records over 3,800 characters are split instead of cut, and unreadable input gets a clear error.

**Turn on the models.** The results above need at least one free key. Without one, Causivern uses its offline playbooks.

```bash
export CAUSIVERN_FREE_MODELS=1
export GROQ_API_KEY=...        # and/or GEMINI_API_KEY, OPENROUTER_API_KEY
uv run python -m causivern_agent PATH_TO_INCIDENT --out result
```

Setting `CAUSIVERN_FREE_MODELS=1` is your statement that these accounts are free-only, with no paid overage, and may receive masked incident records.

## Break a live platform

[`demo/platform`](demo/platform/README.md) is a small parcel pipeline in plain Python and SQLite, with no cloud or extra dependencies. Reset, run it, break it in one of five documented ways, and investigate the packed export with the same CLI:

```bash
uv run python -m demo.platform reset
uv run python -m demo.platform run
uv run python -m demo.platform break wrong-join
uv run python -m demo.platform investigate
```

Then install the guard and break it the same way again. The run stops before anything is loaded:

```bash
uv run python -m demo.platform install-guard
uv run python -m demo.platform break wrong-join
```

The four faults make the real check fail and write an alert; the fifth, planned maintenance, is a false alarm. The investigator only receives the archive packed from `export/`, which never names the injected choice. See the [platform README](demo/platform/README.md) for every choice.

## How it works

```mermaid
flowchart LR
    A["Incident export<br/>folder, zip or JSON"] --> B["Read<br/>read-only tools,<br/>secrets masked"]
    B --> C["Ask<br/>competing explanations"]
    C --> D["Test<br/>search for proof or disproof"]
    D --> E["Check<br/>code verifies every quote"]
    E -->|not proven| C
    E -->|proven| H["Fix<br/>patch, reason, risks, rollback"]
    H --> I["Check the patch<br/>code compares it with the records"]
    I --> J["Guard<br/>a check that code proves<br/>on the same records"]
    J --> F["Approval package<br/>cause, evidence, fix, guard, trace"]
    F --> G["Decide<br/>a person"]
```

1. **Read.** Read-only tools collect the records. Secrets are masked, and text that looks like an instruction is set aside.
2. **Ask.** A model lists competing explanations and the searches that could prove or refute each one.
3. **Test.** Causivern runs those searches, and the model quotes a record for every claim it makes.
4. **Check.** Code, not the model, confirms that each quote is really in the record. The model gets one retry. If the cause is still not proven, Causivern withholds it and says what is missing.
5. **Fix.** A separate step reads the most relevant records at full retrieved length (up to 4,000 characters each) and writes the smallest fix, with its reason, risks, validation and rollback. Code then checks that every line the patch removes or keeps is really in the records. A patch that fails twice is dropped.
6. **Guard.** Causivern writes a small check for the place that failed. Code runs it on the version that worked, the version that failed and the fix. A guard that lets the failure through, or stops a working version, is never shown. [How guards work](docs/guards.md).
7. **Decide.** A person approves, rejects or asks for more, and accepts the guard or not. Nothing is ever applied or installed.

If no model answers, nine generic playbooks and an `unknown` fallback take over, so an investigation always ends in an honest result.

### What each investigation answers

| Requirement | What the package contains |
|---|---|
| Observe | Incident or false alarm, grouped alerts, failure class, severity, business impact, first affected component, affected parts downstream |
| Investigate | Competing hypotheses, evidence for and against, dependencies, timeline, full tool trace |
| Diagnose | Symptom, root cause and its location, causal chain, confidence, missing evidence |
| Recommend | Smallest proposed change with its reason, patch check, risks, validation and rollback |
| Prevent | A guard against a repeat, with the result on each version and how long before the alert it would have stopped the failure |
| Review | Approve, reject or request more investigation. The decision, reviewer, time and reason are in the JSON and Markdown packages |

### What goes in, and what comes out

| | Format |
|---|---|
| **Input** | A folder, a zip or any JSON export holding logs, metrics, configs, changes, code, run history or alerts. File and field names decide what each record is. The optional [v1 bundle format](docs/bundles.md) adds declared impact and SLA. |
| **`package.json`** | The full diagnosis for machines, checked against the [v1 schema](packages/contracts/schema/v1.json): signal, class, severity, affected parts, evidence, hypotheses, timeline, dependencies, root cause, confidence, missing evidence, proposed fix. [Example](docs/evidence/api-rate-limit/package.json). |
| **`package.md`** | The same report for people. [Example](docs/evidence/api-rate-limit/package.md). |
| **`trace.json`** | Every step, tool call, search and changed decision, with models, tokens and time. [Example](docs/evidence/api-rate-limit/trace.json). |

A new kind of failure needs [one playbook and one test incident](docs/investigation.md#add-a-failure-class), not a redesign.

## System design

```mermaid
flowchart LR
    subgraph Browser
        U["Visitor or reviewer"]
    end
    subgraph Vercel["Web: Next.js on Vercel"]
        P["proxy.ts<br/>session check,<br/>security headers"]
        R["Server routes /api/*<br/>origin check, hold the API token"]
        S["Public pages<br/>/, /demo, /proof<br/>recorded runs, no API needed"]
    end
    subgraph Render["API: FastAPI on Render"]
        A["Auth<br/>operator token or account session"]
        W["Workspace store<br/>every query scoped to one account"]
        X["Background worker<br/>resumable checkpoints"]
    end
    subgraph Agent["Investigation engine (packages/agent)"]
        N["Normalize upload<br/>folder, zip, JSON"]
        T["Read-only tools<br/>+ redaction"]
        M["Free model pool<br/>Groq, Gemini, OpenRouter"]
        V["Code checks<br/>quotes, patch, guard"]
        PB["Offline playbooks<br/>fallback"]
    end
    DB[("PostgreSQL on Supabase<br/>SQLite locally")]

    U -->|HttpOnly cookie| P --> R -->|Bearer token| A --> W --> DB
    P --> S
    W --> X --> N --> T --> M --> V
    T --> PB
    X -->|package, trace, events| DB
```

| Layer | Runs on | Responsibility |
|---|---|---|
| Web | Vercel Hobby (free) | Pages, sign-in forms, proxy routes. The API token never reaches the browser. |
| API | Render Free, Docker | Auth, per-account workspaces, daily run limit, run lifecycle, reviews. |
| Engine | Inside the API process | Normalise, retrieve, reason, verify, write the fix and the guard. |
| Store | Supabase Free PostgreSQL, SQLite locally | Incidents, runs, revisions, reviews, checkpoints, encrypted provider keys. |
| Models | Free tiers only | Masked records only. On quota or error the pool rotates, then falls back to playbooks. |

### One investigation, end to end

```mermaid
sequenceDiagram
    autonumber
    actor R as Reviewer
    participant Web as Next.js
    participant API as FastAPI
    participant Eng as Engine
    participant LLM as Free model
    R->>Web: Upload incident (zip or JSON)
    Web->>API: POST /incidents (token, size-limited)
    API->>Eng: Normalise, mask secrets, store
    R->>Web: Start investigation
    Web->>API: POST /incidents/{id}/runs
    API-->>Web: 202 run id
    loop Until proven, or abstain
        Eng->>LLM: Masked records, competing hypotheses
        LLM-->>Eng: Claims with quotes
        Eng->>Eng: Code verifies every quote
    end
    Eng->>LLM: Write smallest fix
    Eng->>Eng: Check patch against records, prove guard
    Web->>API: GET /runs/{id}/events (live steps)
    API-->>Web: Package, trace
    R->>Web: Approve, reject or ask for more
    Web->>API: POST /runs/{id}/review
    Note over API: Records the decision only.<br/>Nothing is applied to any system.
```

### Security boundaries

| Boundary | How it is enforced |
|---|---|
| Browser to web | HttpOnly `SameSite=Lax` session cookie, exact-origin check on every write, framing denied |
| Web to API | Server-side bearer token, constant-time comparison; sessions stored only as SHA-256 digests |
| Accounts | scrypt passwords, emails kept only as a keyed fingerprint, throttled sign-in and sign-up, 30 runs a day, 20 MiB storage |
| Uploads | 4 MiB in the browser, 10 MiB through the API; standard zip compression only, with entries counted by their real decompressed size; at most 2,000 files; folders skip links and hidden files |
| Evidence | Read-only typed tools, no shell, SQL or URL fetch; secrets masked before any model, log or export |
| Decisions | Review writes an internal record only, with revision and idempotency checks |

## What it will never do

- **Guess.** Every claim cites a record that a tool actually retrieved. Unproven causes are withheld.
- **Touch your systems.** Every tool is read-only, before and after approval. There is no shell, write, delete or open web access in the code.
- **Take orders from a log line.** Evidence is untrusted. Instructions inside it are reported and [never followed](docs/evidence/injection-in-log/package.md).
- **Leak a secret.** Recognised credentials, emails and phone numbers are [masked](docs/evidence/secret-in-log/package.md) before a model, a log or an export sees them.
- **Spend money.** Only free models are allowed. There is no paid fallback.

See [security verification](docs/security-verification.md) and [zero-cost operation](docs/zero-cost.md).

## The web app

| | |
|---|---|
| ![Demo incidents, sorted by severity, with confidence and failure-class charts](docs/screenshots/demo-incidents.webp) | ![An incident: root cause, location, impact, confidence and run telemetry](docs/screenshots/incident-overview.webp) |
| **Demo.** Every recorded incident, most severe first | **Incident.** Root cause, where it began, impact and confidence |
| ![Diagnosis with cited evidence beside the human review panel](docs/screenshots/diagnosis-review.webp) | ![Results page with every live run, including the worse ones](docs/screenshots/results.webp) |
| **Diagnosis.** Every claim links to its evidence; a person decides | **Results.** Every run, including the earlier, worse ones |

![An investigation in the workspace](docs/screenshots/investigation.webp)

| Page | Access | What it shows |
|---|---|---|
| [`/`](https://causivern.vercel.app) | Public | One recorded incident, told from its alert back to its cause |
| [`/demo`](https://causivern.vercel.app/demo) | Public | Ten recorded agent runs with step-by-step replay, plus three small samples |
| [`/proof`](https://causivern.vercel.app/proof) | Public | Every result, including the earlier, worse runs |
| `/signup`, `/signin` | Public | Create an account or sign in |
| `/workspace` | Account | Your own incidents: upload one, watch it being investigated, record a decision |
| `/settings` | Operator | Free model providers and encrypted keys |

Each account sees only its own workspace, and may run 30 investigations a day. Emails are stored only as a keyed fingerprint.

The API runs on a free host that sleeps after 15 idle minutes. Opening a public page wakes it, straight from the visitor's browser, and a small light shows when it is ready. The page then stops asking, so an idle tab never keeps the host awake. The public pages do not depend on it.

The pages work with a keyboard, at 200% zoom, with reduced motion and without JavaScript. [Accessibility](ACCESSIBILITY.md).

## Run the full stack

You need Docker with Compose. This starts the same API as the hosted site and the live workspace, with a persistent SQLite database.

```bash
export CAUSIVERN_API_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
docker compose up --build
```

Open http://localhost:3000/signup and create an account. It stays on your machine. Stop with `docker compose down`; your data is kept.

Encrypted provider keys, native development, hosting, backup and recovery are covered in the [deployment guide](docs/deployment.md).

<details>
<summary>Develop without Docker</summary>

You also need Node 22 or later and pnpm 11.13.1.

```bash
uv sync --frozen
pnpm install --frozen-lockfile
pnpm dev
```

This serves the web app with synthetic data at http://localhost:3000. To connect it to a live API, start the scoped API as shown in the [deployment guide](docs/deployment.md) and set these for the web server:

| Variable | Purpose |
|---|---|
| `CAUSIVERN_API_URL` | API address, for example `http://127.0.0.1:8000`. HTTPS is required outside loopback and Compose. |
| `CAUSIVERN_API_TOKEN` | API token. It stays on the server and never reaches the browser. |
| `CAUSIVERN_WEB_ACCESS_TOKEN` | Optional operator password for `/settings`, at least 16 characters and different from the API token. |
| `CAUSIVERN_WEB_ORIGIN` | Exact web address. Writes from any other origin are refused. |

</details>

## Checks

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run mypy
pnpm contracts:check
pnpm --filter @causivern/web test
pnpm typecheck && pnpm build
python3 scripts/check_docs.py
uv run python scripts/verify_submission.py
```

Tests use synthetic data and block network sockets. Reproduce the results with `uv run python evaluations/run_unseen.py`, and add `--live` to use your own free keys.

## Repository

| Path | Contents |
|---|---|
| [`packages/agent`](packages/agent) | Reasoning loop, playbooks, timeline, redaction, review, free model pool |
| [`packages/connectors`](packages/connectors) | Turns any export into evidence; read-only tools |
| [`packages/contracts`](packages/contracts) | Versioned data contracts, JSON Schema and OpenAPI |
| [`apps/api`](apps/api) | FastAPI service |
| [`apps/web`](apps/web) | Next.js site and workspace |
| [`evaluations`](evaluations) | Test incidents, scoring and recorded results |
| [`docs/evidence`](docs/evidence) | Ten investigations with approval packages and reasoning traces |
| [`demo/platform`](demo/platform/README.md) | Small breakable parcel pipeline for live demos |

## Documentation

| For judges | For engineers |
|---|---|
| [Design document](docs/design-document.md) (4 pages) | [Architecture](docs/architecture.md) and [contracts](docs/contracts.md) |
| [Guards](docs/guards.md) | [Free model routing](docs/model-pool.md) |
| [Evaluation report](docs/evaluation-report.md) | [How an investigation works](docs/investigation.md), and how to extend it |
| [Model and usage declaration](docs/usage-declaration.md) | [Incident bundle format](docs/bundles.md) |
| [Security verification](docs/security-verification.md) | [Accessibility](ACCESSIBILITY.md) |
| [Product and business model](docs/product.md) | [Deployment and recovery](docs/deployment.md) |
| [Submission checklist](docs/level1-submission.md) | [Security policy](SECURITY.md) |
| [Competition requirements](docs/requirements.md) | [Contributing](CONTRIBUTING.md) and [agent rules](AGENTS.md) |

## Limits

- Every incident here is synthetic. None came from a real company or from the organizers.
- Live results vary with the free models available that day.
- Failure class is weaker than root cause: 11 of 18 on the submitted code. Several labels overlap.
- Results move between runs: from 15 to 18 components.
- The patch check proves that a patch fits the records. It cannot prove that the new lines are right, so a person must review them.
- A guard watches one place for one kind of failure. Many are only partly proven, because the records hold no version from before the change.
- People's addresses are masked before a model sees them. A service account keeps its short name, without its project.
- Masking finds common patterns. Other sensitive content needs source-specific rules.
- Accounts have no password reset, email check or self-service deletion yet.
- A manual screen-reader review is still to be done. Automated accessibility checks pass.

## Team and licence

Team **Unexpectedly_Qualifd**: Harshavardhan K (team leader, [Harsha-code-per](https://github.com/Harsha-code-per)), Sanjjith B ([Sanjjith27](https://github.com/Sanjjith27)), Cholan Abhaynadh Kinnera ([Cholan-kinnera](https://github.com/Cholan-kinnera)) and Loktrishal K. AI coding assistance is [declared here](docs/usage-declaration.md#development-assistance-declaration).

Licensed under [Apache 2.0](LICENSE). Closing photo on the landing page: highway interchange at night by Ishan (@seefromthesky) on [Unsplash](https://unsplash.com/photos/N2HtDFA-AgM), Unsplash License.
