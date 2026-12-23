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


class QuotaExceeded(BudgetExceeded):
    """A provider or shared account quota is exhausted."""


class DailyQuotaExceeded(QuotaExceeded):
    """A request would exceed the configured daily quota."""


class ContextBudgetExceeded(BudgetExceeded):
    """A specific model cannot fit the request."""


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
        if self.remaining_seconds <= 0 or self.calls >= self.max_calls:
            raise BudgetExceeded("incident model budget exhausted")
        if self.reserved_tokens + tokens > self.max_tokens:
            raise ContextBudgetExceeded(
                "request exceeds remaining incident token budget"
            )

    def reserve(self, tokens: int) -> None:
        self.check(tokens)
        self.calls += 1
        self.reserved_tokens += tokens

    def cancel_reservation(self, tokens: int) -> None:
        """Rollback an unsubmitted request before yielding control."""
        self.calls -= 1
        self.reserved_tokens -= tokens


class AccountQuota:
    """In-memory shared limits for one provider account, across model routes."""

    def __init__(
        self, calls_per_minute: int, daily_calls: int, daily_tokens: int
    ) -> None:
        if min(calls_per_minute, daily_calls, daily_tokens) <= 0:
            raise ValueError("quota limits must be positive")
        self.calls_per_minute = calls_per_minute
        self.max_daily_calls = daily_calls
        self.max_daily_tokens = daily_tokens
        self.day = datetime.now(UTC).date()
        self.daily_calls = 0
        self.daily_tokens = 0
        self.recent_calls: deque[float] = deque()

    def refresh(self) -> None:
        now = monotonic()
        day = datetime.now(UTC).date()
        if day != self.day:
            self.day = day
            self.daily_calls = 0
            self.daily_tokens = 0
        while self.recent_calls and now - self.recent_calls[0] >= 60:
            self.recent_calls.popleft()

    def available(self) -> bool:
        self.refresh()
        return (
            self.daily_calls < self.max_daily_calls
            and self.daily_tokens < self.max_daily_tokens
            and len(self.recent_calls) < self.calls_per_minute
        )

    def minute_full(self) -> bool:
        """True when only the per-minute limit blocks this account."""
        self.refresh()
        return (
            len(self.recent_calls) >= self.calls_per_minute
            and self.daily_calls < self.max_daily_calls
            and self.daily_tokens < self.max_daily_tokens
        )

    def reserve(self, tokens: int) -> None:
        if tokens < 0:
            raise ValueError("token reservation must be nonnegative")
        self.refresh()
        if (
            self.daily_calls >= self.max_daily_calls
            or self.daily_tokens + tokens > self.max_daily_tokens
        ):
            raise DailyQuotaExceeded("configured provider quota exhausted")
        if len(self.recent_calls) >= self.calls_per_minute:
            raise QuotaExceeded("configured provider quota exhausted")
        self.daily_calls += 1
        self.daily_tokens += tokens
        self.recent_calls.append(monotonic())

    def cancel_reservation(self, tokens: int) -> None:
        """Rollback a reservation before the event loop yields."""
        self.daily_calls -= 1
        self.daily_tokens -= tokens
        self.recent_calls.pop()

    def charge_extra(self, tokens: int) -> None:
        self.daily_tokens += tokens


class ProfileQuota(AccountQuota):
    """A model-specific quota optionally sharing an account-wide coordinator."""

    def __init__(
        self, profile: ModelProfile, *, account: AccountQuota | None = None
    ) -> None:
        super().__init__(
            profile.calls_per_minute, profile.daily_calls, profile.daily_tokens
        )
        self.profile = profile
        self.account = account

    def reserve(self, tokens: int) -> None:
        super().reserve(tokens)
        if self.account is not None:
            try:
                self.account.reserve(tokens)
            except QuotaExceeded:
                super().cancel_reservation(tokens)
                raise

    def charge_extra(self, tokens: int) -> None:
        super().charge_extra(tokens)
        if self.account is not None:
            self.account.charge_extra(tokens)
