"""Opt-in single synthetic model call. Never use a real incident or paid account."""

import argparse
import asyncio
import os
from pathlib import Path

from causivern_agent.budget import ProfileQuota, RunBudget
from causivern_agent.model_config import ModelProfile
from causivern_agent.model_gateway import Message, ModelGateway
from pydantic import BaseModel, ConfigDict


class SmokeResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    summary: str


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("profile", type=Path, help="Local trusted model profile JSON")
    args = parser.parse_args()
    if os.getenv("CAUSIVERN_LIVE_SMOKE") != "1":
        raise SystemExit(
            "Set CAUSIVERN_LIVE_SMOKE=1 only after verifying free account access."
        )
    profile = ModelProfile.model_validate_json(args.profile.read_text())
    budget = RunBudget(
        max_calls=1,
        max_tokens=profile.context_tokens,
        max_seconds=profile.timeout_seconds,
    )
    result = await ModelGateway(profile, quota=ProfileQuota(profile)).complete(
        [
            Message(
                role="user",
                content="Summarize this synthetic event: a test scheduler completed a job.",
            )
        ],
        SmokeResult,
        budget,
        prompt_version="model-smoke-v1",
        data_kind="synthetic",
    )
    print(result.usage.model_dump_json())


if __name__ == "__main__":
    asyncio.run(main())
