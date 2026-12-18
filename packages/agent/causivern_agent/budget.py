"""Conservative per-run and per-profile in-memory request budgeting."""

from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from math import isfinite
from time import monotonic

from causivern_contracts.models import Usage

from .model_config import ModelProfile


class BudgetExceeded(RuntimeError):
    """A request would exceed a configured budget."""


@dataclass
class RunBudget:
    max_calls: int
    max_tokens: int
    max_seconds: float
    started: float = field(default_factory=monotonic, init=False)
    calls: int = field(default=0, init=False)
    reserved_tokens: int = field(default=0, init=False)
    usage: list[Usage] = field(default_factory=list, init=False)

    def __post_init__(self) -> None:
        if (
            not isfinite(self.max_seconds)
            or min(self.max_calls, self.max_tokens, self.max_seconds) <= 0
        ):
            raise ValueError("run budget must be positive")

    @property
    def remaining_seconds(self) -> float:
        return max(0, self.max_seconds - (monotonic() - self.started))

    def check(self, tokens: int) -> None:
        if tokens < 0:
            raise ValueError("token reservation must be nonnegative")
        if (
            self.remaining_seconds <= 0
            or self.calls >= self.max_calls
            or self.reserved_tokens + tokens > self.max_tokens
        ):
            raise BudgetExceeded("incident model budget exhausted")

    def reserve(self, tokens: int) -> None:
        self.check(tokens)
        self.calls += 1
        self.reserved_tokens += tokens

    def cancel_reservation(self, tokens: int) -> None:
        """Rollback an unsubmitted request before yielding control."""
        self.calls -= 1
        self.reserved_tokens -= tokens


class ProfileQuota:
    """Use one instance per configured profile and process."""

    def __init__(self, profile: ModelProfile) -> None:
        self.profile = profile
        self.day = datetime.now(UTC).date()
        self.daily_calls = 0
        self.daily_tokens = 0
        self.recent_calls: deque[float] = deque()

    def reserve(self, tokens: int) -> None:
        if tokens < 0:
            raise ValueError("token reservation must be nonnegative")
        now = monotonic()
        day = datetime.now(UTC).date()
        if day != self.day:
            self.day = day
            self.daily_calls = 0
            self.daily_tokens = 0
        while self.recent_calls and now - self.recent_calls[0] >= 60:
            self.recent_calls.popleft()
        if (
            self.daily_calls >= self.profile.daily_calls
            or self.daily_tokens + tokens > self.profile.daily_tokens
            or len(self.recent_calls) >= self.profile.calls_per_minute
        ):
            raise BudgetExceeded("configured provider quota exhausted")
        self.daily_calls += 1
        self.daily_tokens += tokens
        self.recent_calls.append(now)
