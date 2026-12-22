"""One adjustable clock for the whole agent.

Every business date (day 3 of the playbook, "I'll pay on the 5th") is read from this clock, so a
seven day cycle can play out in minutes and a promise made for next month can still expire in a demo.
Plumbing such as retries and leases uses real time and never touches this.
"""

from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
SECONDS_PER_DAY = 86_400


@dataclass(frozen=True, slots=True)
class Clock:
    """Business time moves in a straight line from an anchor, at `seconds_per_day` real seconds a day."""

    anchor_real: datetime
    anchor_business: datetime
    seconds_per_day: float = SECONDS_PER_DAY
    paused: bool = False

    def at(self, real: datetime) -> datetime:
        if self.paused:
            return self.anchor_business
        return self.anchor_business + (real - self.anchor_real) * (SECONDS_PER_DAY / self.seconds_per_day)

    def real_time_of(self, business: datetime) -> datetime | None:
        """When a business moment will really happen. None while the clock is paused."""
        if self.paused:
            return None
        return self.anchor_real + (business - self.anchor_business) * (self.seconds_per_day / SECONDS_PER_DAY)

    def changed(self, real: datetime, *, seconds_per_day: float | None = None, paused: bool | None = None) -> Clock:
        """Change speed or pause without business time ever jumping."""
        return Clock(
            anchor_real=real,
            anchor_business=self.at(real),
            seconds_per_day=self.seconds_per_day if seconds_per_day is None else seconds_per_day,
            paused=self.paused if paused is None else paused,
        )

    def moved_to(self, real: datetime, business: datetime) -> Clock:
        """Jump forward. Business time never goes back."""
        return replace(self, anchor_real=real, anchor_business=max(business, self.at(real)))


def business_date(moment: datetime) -> date:
    """The calendar date in India, which is what a customer means by "the 30th"."""
    return moment.astimezone(IST).date()


def end_of(day: date) -> datetime:
    """The first moment after `day` is over in India."""
    return datetime.combine(day + timedelta(days=1), time.min, tzinfo=IST).astimezone(UTC)
