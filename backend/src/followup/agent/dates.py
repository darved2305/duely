"""Works out what a date phrase means, without a model.

Language models are good at noticing that "this Friday" is a date and unreliable at knowing which one. So the
model points at the words, and this does the calendar. A phrase it does not know is left to the model.
"""

import re
from calendar import monthrange
from collections.abc import Iterator
from datetime import date, timedelta
from typing import NamedTuple


class Span(NamedTuple):
    """The days a phrase could mean, and the one to use. `best` is None when the phrase is ambiguous."""

    first: date
    last: date
    best: date | None


_MONTH_NAMES = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MONTHS = {name: number for number, name in enumerate(_MONTH_NAMES, start=1)}
_WEEKDAYS = {name: index for index, name in enumerate(("mon", "tue", "wed", "thu", "fri", "sat", "sun"))}
_MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
_DAY = r"(\d{1,2})(?:st|nd|rd|th)?"


def spans_in(text: str, received: date) -> list[Span]:
    """Every period the text could mean. Exact dates win: "Friday 25 Dec" is only read once."""
    words = text.lower()
    exact = list(_exact_dates(words, received))
    return exact or [*_months(words, received), *_weeks(words, received), *_days(words, received)]


def meaning_of(text: str, received: date) -> date | None:
    """The one day a phrase means, or None if it is unknown or could mean several."""
    meanings = {span.best for span in spans_in(text, received)}
    return meanings.pop() if len(meanings) == 1 else None


def exact_dates_in(text: str, received: date) -> set[date]:
    """Dates written with their month, such as "10th January". Used to notice one that was left out."""
    return {span.first for span in _exact_dates(text.lower(), received)}


def is_vague(text: str, received: date) -> bool:
    """True for a period such as "next week". "Month end" is close enough to one day to count as one."""
    spans = spans_in(text, received)
    return not spans or any((span.last - span.first).days > 3 for span in spans)


def _one(day: date | None) -> Iterator[Span]:
    if day:
        yield Span(day, day, day)


def _exact_dates(words: str, received: date) -> Iterator[Span]:
    for match in re.finditer(r"\b(\d{4})-(\d{2})-(\d{2})\b", words):
        yield from _one(_real_date(int(match[1]), int(match[2]), int(match[3])))
    # Two numbers with a dot between them are an amount, such as 1.5 lakh. With a year they are a date.
    for match in re.finditer(r"(?<![\d.])(\d{1,2})(?:/(\d{1,2})(?![\d/.-])|[/.-](\d{1,2})[/.-](?:20)?\d{2}\b)", words):
        yield from _one(_coming(received, int(match[2] or match[3]), int(match[1])))
    for match in re.finditer(rf"\b{_DAY}\s*(?:of\s+)?{_MONTH}\b", words):
        yield from _one(_coming(received, _MONTHS[match[2]], int(match[1])))
    for match in re.finditer(rf"\b{_MONTH}\s+{_DAY}\b(?!\s*(?:lakh|k\b))", words):
        yield from _one(_coming(received, _MONTHS[match[1]], int(match[2])))


def _months(words: str, received: date) -> Iterator[Span]:
    for match in re.finditer(rf"\b(first|1st|second|2nd|third|3rd)\s+week\s+(?:of\s+)?{_MONTH}\b", words):
        week = {"f": 1, "1": 1, "s": 2, "2": 2, "t": 3, "3": 3}[match[1][0]]
        yield _in_month(received, _MONTHS[match[2]], week * 7 - 6, week * 7, best=week * 7)
    for match in re.finditer(rf"\bmid[\s-]*(?:of\s+)?{_MONTH}\b", words):
        yield _in_month(received, _MONTHS[match[1]], 10, 20, best=15)
    for match in re.finditer(rf"\bend\s+(?:of\s+)?{_MONTH}\b", words):
        yield _in_month(received, _MONTHS[match[1]], 28, 31, best=31)
    for match in re.finditer(rf"\b(?<!week )(?:by|in|during)\s+{_MONTH}\b", words):
        yield _in_month(received, _MONTHS[match[1]], 25, 31, best=31)
    if re.search(r"\b(month[\s-]*end|end of (?:the|this) month|mahine ke (?:end|aakhir))\b", words):
        end = date(received.year, received.month, monthrange(received.year, received.month)[1])
        yield Span(end - timedelta(days=3), end, end)


def _weeks(words: str, received: date) -> Iterator[Span]:
    sunday = received + timedelta(days=6 - received.weekday())
    if re.search(r"\b(this week|is hafte)\b", words):
        yield Span(received, sunday, sunday)
    if re.search(r"\b(next week|agle hafte)\b", words):
        yield Span(sunday + timedelta(days=1), sunday + timedelta(days=7), sunday + timedelta(days=7))
    for match in re.finditer(r"\b(next\s+)?(mon|tue|wed|thu|fri|sat|sun)(?:day|sday|nesday|rsday|urday)\b", words):
        first = received + timedelta(days=(_WEEKDAYS[match[2]] - received.weekday()) % 7)
        if match[1] or first == received:
            # People disagree about "next Friday", so the model's answer is used if it is one of the two.
            yield Span(first, first + timedelta(days=7), None)
        else:
            yield from _one(first)


def _days(words: str, received: date) -> Iterator[Span]:
    for pattern, ahead in ((r"today|aaj", 0), (r"tomorrow|kal", 1), (r"parso|day after tomorrow", 2)):
        if re.search(rf"\b(?<!after )(?:{pattern})\b", words):
            yield from _one(received + timedelta(days=ahead))
    for match in re.finditer(r"\b(?:within|in|after)\s+(\d{1,2})\s+(day|week)s?\b", words):
        day = received + timedelta(days=int(match[1]) * (7 if match[2] == "week" else 1))
        yield Span(day - timedelta(days=1), day + timedelta(days=1), day)
    for match in re.finditer(rf"\b(?:on|by)\s+(?:the\s+)?{_DAY}\b(?!\s*(?:lakh|k\b|,|%|days?|weeks?))", words):
        number = int(match[1])
        month = received.month if number >= received.day else received.month + 1
        yield from _one(_real_date(received.year + (month > 12), (month - 1) % 12 + 1, number))


def _real_date(year: int, month: int, day: int) -> date | None:
    return date(year, month, day) if 1 <= month <= 12 and 1 <= day <= monthrange(year, month)[1] else None


def _coming(received: date, month: int, day: int) -> date | None:
    """The next time a day and month come round. A few weeks ago still means this year."""
    for year in (received.year, received.year + 1):
        found = _real_date(year, month, day)
        if found and found >= received - timedelta(days=60):
            return found
    return None


def _in_month(received: date, month: int, first: int, last: int, *, best: int) -> Span:
    year = received.year if month >= received.month else received.year + 1
    end = monthrange(year, month)[1]
    return Span(date(year, month, first), date(year, month, min(last, end)), date(year, month, min(best, end)))
