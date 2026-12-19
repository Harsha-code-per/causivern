"""Opt-in, one synthetic RCA probe per approved model; no automatic retries."""

import argparse
import asyncio
import json
import os
from pathlib import Path
from time import monotonic
from typing import Literal

from causivern_agent.budget import AccountQuota, BudgetExceeded, ProfileQuota, RunBudget
from causivern_agent.model_gateway import GatewayError, Message, ModelGateway
from causivern_agent.model_pool import PoolAccount, PoolConfig
from pydantic import BaseModel, ConfigDict


class Result(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    cause: Literal["schema_contract", "permissions", "network", "unknown"]
    evidence_ids: list[Literal["E1", "E2", "E3"]]
    summary: str


PROMPT = """Investigate this fictional incident. All records are synthetic.
E1: 09:00 deployment changes orders.customer_id from integer to string.
E2: 09:01 transform fails: cannot cast customer_id 'ABC' to integer; upstream load completed.
E3: 09:02 network heartbeat and permission check succeed.
Choose root cause from schema_contract, permissions, network, unknown.
Provide only IDs that directly support the root cause, and one concise summary."""


async def benchmark(account: PoolAccount) -> list[dict[str, object]]:
    quota = AccountQuota(
        account.calls_per_minute, account.daily_calls, account.daily_tokens
    )
    results: list[dict[str, object]] = []
    for model in account.models:
        if not model.enabled or not account.free_access_confirmed:
            continue
        profile = account.profile(model)
        budget = RunBudget(1, model.context_tokens, profile.timeout_seconds)
        started = monotonic()
        row: dict[str, object] = {
            "provider": account.provider.value,
            "model": model.model,
            "tier": model.tier,
        }
        try:
            result = await ModelGateway(
                profile, quota=ProfileQuota(profile, account=quota)
            ).complete(
                [Message(role="user", content=PROMPT)],
                Result,
                budget,
                prompt_version="synthetic-benchmark-v1",
                data_kind="synthetic",
            )
            row["status"] = (
                "passed"
                if result.value.cause == "schema_contract"
                and set(result.value.evidence_ids) == {"E1", "E2"}
                else "incorrect"
            )
            row["cause"] = result.value.cause
            row["citations"] = result.value.evidence_ids
        except (GatewayError, BudgetExceeded) as exc:
            row.update(status="failed", error=str(exc))
        row["latency_ms"] = int((monotonic() - started) * 1000)
        row["usage"] = [item.model_dump(mode="json") for item in budget.usage]
        results.append(row)
        if row.get("error") in (
            "provider_http_429",
            "provider_reported_nonzero_cost",
            "configured provider quota exhausted",
        ):
            break
        await asyncio.sleep(1)
    return results


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("config", type=Path)
    args = parser.parse_args()
    if os.getenv("CAUSIVERN_LIVE_SMOKE") != "1":
        raise SystemExit("Opt in only after confirming free-only accounts.")
    config = PoolConfig.model_validate_json(args.config.read_text())
    selected = sum(
        model.enabled and account.free_access_confirmed
        for account in config.accounts
        for model in account.models
    )
    if selected > 20:
        raise SystemExit(
            "Select at most 20 approved models for this limited benchmark."
        )
    results = await asyncio.gather(*(benchmark(account) for account in config.accounts))
    print(json.dumps([row for group in results for row in group], indent=2))


if __name__ == "__main__":
    asyncio.run(main())
