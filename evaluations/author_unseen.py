"""Author the unseen evaluation set with an independent model (#99).

The author model sees only the official failure classes and the bundle format. It never
sees the playbooks, prompts or product code, so its wording is not tuned to them. The
diagnosing pool must use different models. Opt-in, synthetic data only:

    CAUSIVERN_LIVE_SMOKE=1 uv run python evaluations/author_unseen.py OUT_DIR [EARLIER_DIR]

With EARLIER_DIR the author is told the causes of that set, so it does not repeat them.
Existing scenarios are kept, so an interrupted run can be resumed.
"""

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

import httpx
from causivern_connectors.bundles import BundleAdapter, BundleError

# (endpoint, key variable, model). None of these may appear in the diagnosing pool.
_GEMINI = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
AUTHORS = (
    *(
        (_GEMINI, "GEMINI_API_KEY", f"gemini-{version}-flash")
        for version in ("3.6", "3.8", "3.7", "3.5")
    ),
    (
        "https://integrate.api.nvidia.com/v1/chat/completions",
        "NVIDIA_API_KEY",
        "nvidia/nemotron-3.5-super-vl-120b-a12b",
    ),
    (
        "https://openrouter.ai/api/v1/chat/completions",
        "OPENROUTER_API_KEY",
        "nvidia/nemotron-3.5-super-vl:free",
    ),
)
CLASSES = {
    "pipeline": "Data pipeline failures",
    "schema_contract": "Schema or data-contract changes",
    "sql_transformation": "SQL or transformation errors",
    "gcp_service": "GCP service degradation or misconfiguration",
    "identity_connectivity": "Authentication, permissions, connectivity",
    "infrastructure_configuration": "Infrastructure or configuration changes",
    "api_dependency": "API failures, rate limits, dependency issues",
    "data_quality": "Data-quality or unexpected source-data conditions",
    "application_framework": "Framework or application-code defects",
}
CASES = [(name, variant) for variant in (1, 2) for name in CLASSES] + [
    ("false_alarm", 1),
    ("false_alarm", 2),
]
PROMPT = """You write realistic synthetic incidents for testing an incident-diagnosis agent on a
logistics company's data platform (Airflow, Dataflow, BigQuery, Pub/Sub, Kafka, dbt, GKE).

Scenario type: {kind}. Variant {variant}: {twist}
{avoid}
Rules:
- 9 to 14 records from varied sources. The alert fires on a symptom downstream of the cause.
- Include 3 to 5 plausible but irrelevant records (other deploys, healthy components, noise).
- The cause must be provable from at least two records, but no record may state the answer
  or name the scenario type. Write raw logs, configs, diffs and metrics as real tools emit them.
- Use fictional names only. No real companies, people, secrets or e-mail addresses.

Return only JSON:
{{"bundle": {{"schema_version": "1.0", "bundle_id": "unseen-{kind_id}-{variant}", "created_at": "2026-12-20T09:00:00Z",
 "signals": [{{"source_id": "s1", "source": "alert", "component": "...", "observed_at": "2026-12-20T..Z", "summary": "..."}}],
 "records": [{{"source_id": "r1", "source": "log|metric|execution|configuration|change|code|source_data|past_incident|metadata|alert", "component": "...", "observed_at": "2026-12-20T..Z", "content": "text or JSON"}}]}},
 "label": {{"root_cause_component": "component value of the record where the cause lives, or null for a false alarm", "acceptable_components": ["other component values an expert would also accept"], "root_cause": "one sentence"}}}}"""
TWISTS = {
    1: "a common failure with an indirect symptom.",
    2: "a subtle failure where the most obvious suspect is innocent.",
}


async def author(
    client: httpx.AsyncClient,
    gate: asyncio.Semaphore,
    out: Path,
    kind: str,
    variant: int,
    earlier: Path | None,
) -> str:
    target = out / f"{kind}-{variant}.json"
    if target.exists():
        return f"kept {target.name}"
    text = (
        "a FALSE ALARM: the signal looks bad but the records show expected, harmless behaviour"
        if kind == "false_alarm"
        else CLASSES[kind]
    )
    used = [
        json.loads(path.read_text())["label"]["root_cause"]
        for path in (sorted(earlier.glob(f"{kind}-*.json")) if earlier else ())
    ]
    prompt = PROMPT.format(
        avoid=f"\nUse a different cause from these: {' '.join(used)}\n" if used else "",
        kind=text,
        kind_id=kind.replace("_", "-"),
        variant=variant,
        twist=TWISTS[variant],
    )
    error = "no attempt"
    for endpoint, key, model in AUTHORS:
        try:
            async with gate:
                response = await client.post(
                    endpoint,
                    headers={"Authorization": f"Bearer {os.environ[key]}"},
                    json={
                        "model": model,
                        "messages": [{"role": "user", "content": prompt}],
                        "max_tokens": 24_000,
                        "temperature": 0.8,
                    },
                )
            response.raise_for_status()
            raw = response.json()["choices"][0]["message"]["content"]
            data: dict[str, Any] = json.loads(raw[raw.index("{") : raw.rindex("}") + 1])
            bundle, label = data["bundle"], data["label"]
            BundleAdapter.from_json(json.dumps(bundle).encode())
            components = {record["component"] for record in bundle["records"]}
            root = label["root_cause_component"]
            if (kind == "false_alarm") != (root is None) or (
                root and root not in components
            ):
                raise ValueError("label does not match the bundle")
        except (
            httpx.HTTPError,
            LookupError,
            TypeError,
            ValueError,
            AttributeError,
            BundleError,
        ) as exc:
            error = type(exc).__name__
            continue
        label["failure_class"] = None if kind == "false_alarm" else kind
        label["is_incident"] = kind != "false_alarm"
        target.write_text(
            json.dumps(
                {"author_model": model, "bundle": bundle, "label": label},
                indent=2,
                ensure_ascii=False,
            )
            + "\n"
        )
        return f"wrote {target.name} ({model})"
    return f"failed {target.name}: {error}"


async def main() -> None:
    if os.getenv("CAUSIVERN_LIVE_SMOKE") != "1" or len(sys.argv) not in (2, 3):
        raise SystemExit(__doc__)
    out = Path(sys.argv[1])
    earlier = Path(sys.argv[2]) if len(sys.argv) == 3 else None
    out.mkdir(parents=True, exist_ok=True)
    gate = asyncio.Semaphore(6)
    async with httpx.AsyncClient(timeout=300) as client:
        tasks = [
            author(client, gate, out, kind, variant, earlier) for kind, variant in CASES
        ]
        for done in asyncio.as_completed(tasks):
            print(await done, flush=True)


if __name__ == "__main__":
    asyncio.run(main())
