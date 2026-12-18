"""Opt-in synthetic inference across the configured, free-only model pool."""

import argparse
import asyncio
import json
import os
from pathlib import Path

from causivern_agent.budget import RunBudget
from causivern_agent.model_gateway import Message
from causivern_agent.model_pool import ModelPool, PoolConfig
from pydantic import BaseModel, ConfigDict


class SmokeResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    summary: str


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("config", type=Path)
    parser.add_argument("--task", choices=("fast", "balanced", "deep"), default="fast")
    args = parser.parse_args()
    if os.getenv("CAUSIVERN_LIVE_SMOKE") != "1":
        raise SystemExit(
            "Enable CAUSIVERN_LIVE_SMOKE=1 only for confirmed free accounts."
        )
    pool = ModelPool(PoolConfig.model_validate_json(args.config.read_text()))
    budget = RunBudget(max_calls=4, max_tokens=60_000, max_seconds=45)
    result = await pool.complete(
        [
            Message(
                role="user",
                content="Summarize fictional evidence: a scheduler successfully completed a test job.",
            )
        ],
        SmokeResult,
        budget,
        prompt_version="free-pool-smoke-v1",
        data_kind="synthetic",
        task=args.task,
    )
    print(
        json.dumps(
            {
                "selected_provider": result.usage.provider,
                "selected_model": result.usage.model,
                "attempts": [record.model_dump(mode="json") for record in budget.usage],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
