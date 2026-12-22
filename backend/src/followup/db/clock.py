"""The shared clock. Kept in the database so the API and every worker agree on the time."""

from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from followup.domain.clock import Clock

from .events import CHANGED, CLOCK, notify
from .tables import ClockRow


async def load_clock(session: AsyncSession, *, lock: bool = False) -> Clock:
    row = await session.get(ClockRow, 1, with_for_update=lock)
    if row is None:
        now = datetime.now(UTC)
        return Clock(now, now)
    return Clock(row.anchor_real, row.anchor_business, row.seconds_per_day, row.paused)


async def save_clock(session: AsyncSession, clock: Clock) -> None:
    await session.merge(
        ClockRow(
            id=1,
            anchor_real=clock.anchor_real,
            anchor_business=clock.anchor_business,
            seconds_per_day=clock.seconds_per_day,
            paused=clock.paused,
        )
    )
    notify(session, CLOCK)
    notify(session, CHANGED)


async def business_now(session: AsyncSession) -> datetime:
    return (await load_clock(session)).at(datetime.now(UTC))
