"""The reader's cache and rate limits, shared by every worker."""

import time
from collections.abc import Callable
from dataclasses import asdict

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from followup.agent.contract import Reading
from followup.agent.quota import Budget, Limits, Observed

from .engine import Sessions
from .tables import CachedReadingRow, ModelBudgetRow


class PostgresReadingCache:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def get(self, key: str) -> Reading | None:
        async with self._sessions() as session:
            row = await session.get(CachedReadingRow, key)
            return Reading.model_validate(row.reading) if row else None

    async def put(self, key: str, reading: Reading, model: str) -> None:
        async with self._sessions.begin() as session:
            values = {"key": key, "reading": reading.model_dump(mode="json"), "model": model}
            await session.execute(insert(CachedReadingRow).values(values).on_conflict_do_nothing())


class PostgresQuota:
    """The token buckets, one locked row for each model. A lock lasts well under a millisecond."""

    def __init__(self, sessions: Sessions, limits: Limits | None = None) -> None:
        self._sessions = sessions
        self._limits = limits or Limits()

    async def reserve(self, model: str, tokens: int) -> float:
        async with self._sessions.begin() as session:
            row = await self._locked(session, model)
            budget, wait = _budget(row).reserve(tokens, time.time())
            _store(row, budget)
            return wait

    async def learn(self, model: str, observed: Observed) -> None:
        await self._change(model, lambda budget, now: budget.corrected(observed, now))

    async def block(self, model: str, seconds: float) -> None:
        await self._change(model, lambda budget, now: budget.blocked(seconds, now))

    async def _change(self, model: str, change: Callable[[Budget, float], Budget]) -> None:
        async with self._sessions.begin() as session:
            row = await self._locked(session, model)
            _store(row, change(_budget(row), time.time()))

    async def _locked(self, session: AsyncSession, model: str) -> ModelBudgetRow:
        row = await session.get(ModelBudgetRow, model, with_for_update=True)
        if row:
            return row
        fresh = Budget.full(self._limits, time.time())
        await session.execute(insert(ModelBudgetRow).values(model=model, **_columns(fresh)).on_conflict_do_nothing())
        return await session.get_one(ModelBudgetRow, model, with_for_update=True)


def _columns(budget: Budget) -> dict[str, float]:
    columns = asdict(budget)
    return {**columns.pop("limits"), **columns}


def _budget(row: ModelBudgetRow) -> Budget:
    limits = Limits(row.requests_per_minute, row.tokens_per_minute, row.requests_per_day)
    return Budget(limits, row.requests, row.tokens, row.requests_today, row.updated_at, row.blocked_until)


def _store(row: ModelBudgetRow, budget: Budget) -> None:
    for name, value in _columns(budget).items():
        setattr(row, name, value)
