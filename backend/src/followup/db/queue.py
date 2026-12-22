"""A job queue in Postgres.

Jobs are added in the same transaction as the change that needs them. Workers claim with SKIP LOCKED, hold a
lease instead of a lock while they work, and give the job back if they die. Delivery is at least once, so every
handler checks the state of the world before it acts.
"""

import random
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import func, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from .engine import Sessions
from .events import CHANGED, JOBS, notify
from .tables import JobRow

LEASE = timedelta(seconds=90)
MAX_ATTEMPTS = 8
LONGEST_WAIT = 300.0

_CLAIM = text("""
    update jobs set status = 'running', attempts = attempts + 1, lease_until = now() + :lease
    where id in (
        select job.id from jobs job
        where (job.status = 'waiting' and job.run_at <= now() or job.status = 'running' and job.lease_until < now())
          and (job.lane is null or not exists (
              select 1 from jobs earlier
              where earlier.lane = job.lane and earlier.id < job.id and earlier.status in ('waiting', 'running')))
        order by job.run_at, job.id
        limit :limit
        for update skip locked
    )
    returning id, kind, payload, attempts
""")


@dataclass(frozen=True, slots=True)
class Job:
    id: int
    kind: str
    payload: dict[str, Any]
    attempts: int

    @property
    def is_last_attempt(self) -> bool:
        return self.attempts >= MAX_ATTEMPTS


class TryLater(Exception):
    """Not a failure. The job is not ready to run, and this does not count as an attempt."""

    def __init__(self, seconds: float, reason: str) -> None:
        super().__init__(reason)
        self.seconds = seconds


def add_job(session: AsyncSession, kind: str, payload: dict[str, Any], *, lane: str | None = None) -> None:
    session.add(JobRow(kind=kind, payload=payload, lane=lane))
    notify(session, JOBS)


async def claim(sessions: Sessions, limit: int) -> list[Job]:
    async with sessions.begin() as session:
        rows = await session.execute(_CLAIM, {"lease": LEASE, "limit": limit})
        return sorted((Job(*row) for row in rows), key=lambda job: job.id)


async def finish(sessions: Sessions, job: Job) -> None:
    async with sessions.begin() as session:
        await session.execute(update(JobRow).where(JobRow.id == job.id).values(status="done", lease_until=None))
        # The next job in this lane may have been waiting for this one.
        notify(session, JOBS)


async def retry(sessions: Sessions, job: Job, error: str) -> None:
    """Wait longer after each failure, with jitter so that failed jobs do not all come back together."""
    wait = random.uniform(0.5, 1.0) * min(2.0**job.attempts, LONGEST_WAIT)
    values: dict[str, Any] = {"status": "waiting", "run_at": func.now() + timedelta(seconds=wait)}
    if job.is_last_attempt:
        values = {"status": "dead"}
    async with sessions.begin() as session:
        await session.execute(
            update(JobRow).where(JobRow.id == job.id).values(**values, lease_until=None, last_error=error[:500])
        )


async def postpone(sessions: Sessions, job: Job, later: TryLater) -> None:
    async with sessions.begin() as session:
        await session.execute(
            update(JobRow)
            .where(JobRow.id == job.id)
            .values(
                status="waiting",
                attempts=JobRow.attempts - 1,
                lease_until=None,
                run_at=func.now() + timedelta(seconds=later.seconds),
                last_error=str(later)[:500],
            )
        )
        notify(session, CHANGED)
