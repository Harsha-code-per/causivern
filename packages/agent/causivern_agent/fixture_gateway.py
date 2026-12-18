"""Credential-free, explicitly labeled deterministic model fixtures for offline tests."""

from collections import deque
from collections.abc import Sequence
from time import monotonic
from typing import Literal

from causivern_contracts.models import Usage
from pydantic import BaseModel, ValidationError

from .budget import RunBudget
from .model_gateway import Completion, GatewayError, Message


class FixtureGateway:
    def __init__(self, responses: Sequence[str]) -> None:
        self.responses = deque(responses)

    async def complete[T: BaseModel](
        self,
        messages: Sequence[Message],
        output: type[T],
        budget: RunBudget,
        *,
        prompt_version: str,
        data_kind: Literal["synthetic", "redacted"],
        seed: int | None = None,
    ) -> Completion[T]:
        if not prompt_version.strip() or len(prompt_version) > 512 or not messages:
            raise GatewayError("missing messages or prompt version")
        if data_kind != "synthetic":
            raise GatewayError("fixture gateway accepts synthetic data only")
        if not self.responses:
            raise GatewayError("fixture responses exhausted")
        started = monotonic()
        budget.reserve(0)
        usage = Usage(
            provider="fixture",
            model="deterministic-fixture-v1",
            prompt_version=prompt_version,
            seed=seed,
            input_tokens=0,
            output_tokens=0,
            model_calls=1,
            tool_calls=0,
            cost_microusd=0,
            elapsed_ms=int((monotonic() - started) * 1000),
        )
        budget.usage.append(usage)
        try:
            value = output.model_validate_json(self.responses.popleft(), strict=True)
        except ValidationError:
            raise GatewayError("fixture_invalid_structured_output") from None
        return Completion(value, usage)
