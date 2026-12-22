"""Shares Groq's rate limits fairly between every worker, and knows the wait before asking.

A request reserves its tokens before it is sent. If the budget is spent, the answer is how long to wait, and
the reader moves to the next model instead of sitting in line. Each Groq model has its own budget.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class Limits:
    """Groq's free plan, until the first answer reports the account's real limits."""

    requests_per_minute: int = 10
    tokens_per_minute: int = 8_000
    requests_per_day: int = 100


@dataclass(frozen=True, slots=True)
class Observed:
    """What Groq's response headers said about the limits."""

    tokens_per_minute: int | None = None
    tokens_left: int | None = None
    requests_per_day: int | None = None
    requests_left_today: int | None = None


@dataclass(frozen=True, slots=True)
class Budget:
    """A token bucket for one model. Pure, so the arithmetic is tested without a database or a clock."""

    limits: Limits
    requests: float
    tokens: float
    requests_today: float
    updated_at: float
    blocked_until: float = 0.0

    @classmethod
    def full(cls, limits: Limits, now: float) -> Budget:
        return cls(limits, limits.requests_per_minute, limits.tokens_per_minute, limits.requests_per_day, now)

    def refilled(self, now: float) -> Budget:
        seconds = max(now - self.updated_at, 0.0)
        limits = self.limits
        return Budget(
            limits,
            min(limits.requests_per_minute, self.requests + seconds * limits.requests_per_minute / 60),
            min(limits.tokens_per_minute, self.tokens + seconds * limits.tokens_per_minute / 60),
            min(limits.requests_per_day, self.requests_today + seconds * limits.requests_per_day / 86_400),
            now,
            self.blocked_until,
        )

    def reserve(self, tokens: int, now: float) -> tuple[Budget, float]:
        """Take one request and its tokens. Returns the new budget and the seconds to wait, 0 if granted."""
        budget = self.refilled(now)
        limits = budget.limits
        # A request larger than a whole minute's budget is let through when the bucket is full.
        needed = min(tokens, limits.tokens_per_minute)
        wait = max(
            budget.blocked_until - now,
            (1 - budget.requests) * 60 / limits.requests_per_minute,
            (needed - budget.tokens) * 60 / limits.tokens_per_minute,
            (1 - budget.requests_today) * 86_400 / limits.requests_per_day,
            0.0,
        )
        if wait > 0:
            return budget, wait
        taken = Budget(
            limits, budget.requests - 1, budget.tokens - needed, budget.requests_today - 1, now, budget.blocked_until
        )
        return taken, 0.0

    def corrected(self, observed: Observed, now: float) -> Budget:
        """Trust Groq over our own estimate. Other programs may be using the same account."""
        budget = self.refilled(now)
        limits = Limits(
            # Groq does not report this one. Paid accounts allow far more than the free plan's ten.
            requests_per_minute=max(budget.limits.requests_per_minute, (observed.tokens_per_minute or 0) // 800),
            tokens_per_minute=observed.tokens_per_minute or budget.limits.tokens_per_minute,
            requests_per_day=observed.requests_per_day or budget.limits.requests_per_day,
        )
        grew = limits.requests_per_minute - budget.limits.requests_per_minute
        return Budget(
            limits,
            budget.requests + grew,
            budget.tokens if observed.tokens_left is None else observed.tokens_left,
            budget.requests_today if observed.requests_left_today is None else observed.requests_left_today,
            now,
            budget.blocked_until,
        )

    def blocked(self, seconds: float, now: float) -> Budget:
        budget = self.refilled(now)
        return Budget(
            budget.limits, budget.requests, 0.0, budget.requests_today, now, max(budget.blocked_until, now + seconds)
        )


class Quota(Protocol):
    async def reserve(self, model: str, tokens: int) -> float: ...

    async def learn(self, model: str, observed: Observed) -> None: ...

    async def block(self, model: str, seconds: float) -> None: ...


class MemoryQuota:
    """For one process, such as an eval run. Workers use the Postgres version in db/quota.py."""

    def __init__(self, limits: Limits | None = None, now: Callable[[], float] = time.time) -> None:
        self._limits = limits or Limits()
        self._now = now
        self._budgets: dict[str, Budget] = {}

    def _get(self, model: str) -> Budget:
        return self._budgets.get(model) or Budget.full(self._limits, self._now())

    async def reserve(self, model: str, tokens: int) -> float:
        self._budgets[model], wait = self._get(model).reserve(tokens, self._now())
        return wait

    async def learn(self, model: str, observed: Observed) -> None:
        self._budgets[model] = self._get(model).corrected(observed, self._now())

    async def block(self, model: str, seconds: float) -> None:
        self._budgets[model] = self._get(model).blocked(seconds, self._now())
