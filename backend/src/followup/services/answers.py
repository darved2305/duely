"""Answers a question from the database. The words around the numbers are fixed, and the numbers are worked out."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from followup.agent.ask import About, Period, Question
from followup.db.clock import business_now
from followup.db.tables import CustomerRow, EventRow, InvoiceRow
from followup.domain.bank import Strength
from followup.domain.clock import business_date
from followup.domain.invoice import NEEDS_PERSON, Status
from followup.domain.money import format_inr, join_words

from .bank import open_payments

MOST_ROWS = 6
type Json = dict[str, object]


@dataclass(frozen=True, slots=True)
class Answer:
    text: str
    rows: list[Json] = field(default_factory=list)
    note: str | None = None
    link: Json | None = None


CANNOT = Answer(
    "I can’t answer that. I can tell you about customers, invoices, promises, disputes, payments and what I have done.",
    note="To change something, use the buttons on the page. I never act on a question.",
)


async def answer(session: AsyncSession, question: Question) -> Answer:
    today = business_date(await business_now(session))
    invoices = list(await session.scalars(select(InvoiceRow).order_by(InvoiceRow.number)))
    open_ones = [row for row in invoices if _balance(row) > 0 and row.status != Status.CLOSED]
    by_size = sorted(open_ones, key=_balance, reverse=True)

    match question.about:
        case About.INVOICE:
            return _invoice(invoices, question.invoice)
        case About.CUSTOMER:
            return await _customer(session, invoices, question.customer, today)
        case About.WAITING:
            waiting = [row for row in by_size if row.status in NEEDS_PERSON]
            if not waiting:
                return Answer("Nothing needs you right now.")
            return Answer(
                f"{_count(len(waiting), 'case')} worth {_total(waiting)} {_is(waiting)} waiting for you. "
                "Start with the largest.",
                [_row(row) for row in waiting[:MOST_ROWS]],
                link={"label": "Open Needs attention", "href": "/attention"},
            )
        case About.EXPECTED if question.period in {Period.ANY, Period.THIS_MONTH}:
            return _expected(invoices, today)
        case About.EXPECTED | About.PROMISES:
            return _promises(open_ones, question, today)
        case About.MISSED:
            missed = _with(by_size, Status.PROMISE_MISSED)
            if missed:
                return _list(missed, f"{_count(len(missed), 'promise')} passed without a payment", "promise_missed")
            return Answer("No. No promised date has passed without a payment.")
        case About.DISPUTES:
            return _list(_with(by_size, Status.DISPUTED), "in dispute", "disputed", none="No invoice is in dispute.")
        case About.SAYS_PAID:
            none = "Nobody is waiting for a payment to be confirmed."
            return _list(
                _with(by_size, Status.CONFIRMING), "said to be paid and not confirmed yet", "confirming", none=none
            )
        case About.SILENT:
            none = "Nobody has gone through all the emails without answering."
            return _list(
                _with(by_size, Status.NO_REPLY), "had every email without a clear answer", "no_reply", none=none
            )
        case About.STOPPED:
            none = "Nobody has asked us to stop."
            return _list(
                _with(by_size, Status.OPTED_OUT), "from customers who asked us to stop", "opted_out", none=none
            )
        case About.LARGEST:
            return _largest(open_ones)
        case About.OLDEST:
            oldest = sorted(open_ones, key=lambda row: row.due_on)[:MOST_ROWS]
            if not oldest:
                return Answer("Nothing is open.")
            days = (today - oldest[0].due_on).days
            text = f"{oldest[0].number} from {oldest[0].customer.name} is the oldest, {days} days overdue."
            return Answer(text, [_row(row, f"{(today - row.due_on).days} days overdue") for row in oldest])
        case About.RECEIVED:
            paid = [row for row in invoices if row.received > 0]
            if not paid:
                return Answer(
                    "No payment has been confirmed yet.", link={"label": "Match bank payments", "href": "/payments"}
                )
            total = format_inr(sum(row.received for row in paid))
            rows = [{**_row(row), "amount": row.received} for row in paid[:MOST_ROWS]]
            return Answer(f"{total} is confirmed, from {_count(len(paid), 'invoice')}.", rows)
        case About.UNMATCHED:
            return await _unmatched(session)
        case About.RECENT:
            return await _recent(session)
        case About.OTHER:
            return CANNOT


def _balance(row: InvoiceRow) -> int:
    return row.amount - row.received - row.credited


def _with(rows: Sequence[InvoiceRow], status: Status) -> list[InvoiceRow]:
    return [row for row in rows if row.status == status]


def _total(rows: Sequence[InvoiceRow]) -> str:
    return format_inr(sum(map(_balance, rows)))


def _count(number: int, one: str) -> str:
    return f"{number} {one if number == 1 else one + 's'}"


def _is(rows: Sequence[object]) -> str:
    return "is" if len(rows) == 1 else "are"


def _day(day: date) -> str:
    return f"{day:%-d %B}"


def _row(row: InvoiceRow, detail: str | None = None) -> Json:
    return {
        "id": row.number,
        "title": f"{row.customer.name}, {row.number}",
        "detail": detail or row.reason,
        "amount": _balance(row),
        "status": row.status,
        "href": f"/invoices/{row.number}",
    }


def _list(rows: list[InvoiceRow], what: str, status: str, *, none: str = "") -> Answer:
    if not rows:
        return Answer(none)
    size = f"{_count(len(rows), 'invoice')} worth {_total(rows)}"
    if status == "promise_missed":
        text = f"{what}, {_total(rows)} in all."
    elif status == "no_reply":
        text = f"{size} {what}."
    else:
        text = f"{size} {_is(rows)} {what}."
    more: Json | None = None
    if len(rows) > MOST_ROWS:
        more = {"label": f"See all {len(rows)}", "href": f"/invoices?status={status}"}
    return Answer(text, [_row(row) for row in rows[:MOST_ROWS]], link=more)


def _invoice(invoices: Sequence[InvoiceRow], number: str | None) -> Answer:
    row = next((row for row in invoices if row.number == number), None)
    if row is None:
        return Answer(f"There is no invoice {number}.")
    owed = f"{format_inr(_balance(row))} is still owed" if _balance(row) else "Nothing is owed"
    text = f"{row.number} is from {row.customer.name}. {owed}. {row.reason}."
    return Answer(
        text,
        [_row(row, f"Due {_day(row.due_on)}")],
        link={"label": f"Open {row.number}", "href": f"/invoices/{row.number}"},
    )


async def _customer(session: AsyncSession, invoices: Sequence[InvoiceRow], name: str | None, today: date) -> Answer:
    names = list(await session.scalars(select(CustomerRow.name)))
    wanted = (name or "").lower().split()
    # The model gives the words from the question. Which customer that is, is looked up here.
    found = [known for known in names if wanted and known.lower().split()[0] == wanted[0]] or [
        known for known in names if wanted and wanted[0] in known.lower()
    ]
    if len(found) != 1:
        return Answer(f"I don’t know a customer called {name}." if name else "Which customer do you mean?")
    rows = [row for row in invoices if row.customer.name == found[0]]
    open_rows = [row for row in rows if _balance(row) > 0 and row.status != Status.CLOSED]
    received = sum(row.received for row in rows)
    parts = _parts(open_rows)
    facts = [f"{found[0]} owes {_total(open_rows)}." if open_rows else f"{found[0]} owes nothing."]
    if received:
        facts.append(f"{format_inr(received)} has been received.")
    if parts:
        facts.append(
            f"They promised {join_words(f'{format_inr(amount)} by {_day(day)}' for day, amount, _ in parts[:3])}."
        )
    elif open_rows:
        facts.append("They have not given a date.")
    slug = rows[0].customer.slug
    detail = [_row(row, f"{(today - row.due_on).days} days overdue") for row in rows]
    return Answer(" ".join(facts), detail, link={"label": f"Open {found[0]}", "href": f"/customers/{slug}"})


def _parts(rows: Sequence[InvoiceRow]) -> list[tuple[date, int, InvoiceRow]]:
    """Every promised payment that is still to come, with a real amount, soonest first."""
    found = []
    for row in rows:
        if row.status not in {Status.PROMISED, Status.CONFIRMING}:
            continue
        claimed = (row.claimed_amount or 0) if row.status == Status.CONFIRMING else 0
        rest = _balance(row) - claimed - sum(part["amount"] or 0 for part in row.promise)
        found += [(date.fromisoformat(part["due_on"]), part["amount"] or max(rest, 0), row) for part in row.promise]
    return sorted((item for item in found if item[1] > 0), key=lambda item: (item[0], -item[1]))


def _period(period: Period, today: date) -> tuple[date, date, str]:
    sunday = today + timedelta(days=6 - today.weekday())
    first_of_next = (today.replace(day=1) + timedelta(days=32)).replace(day=1)
    end_of_next = (first_of_next + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    return {
        Period.TODAY: (today, today, "today"),
        Period.THIS_WEEK: (today, sunday, f"by {_day(sunday)}"),
        Period.NEXT_WEEK: (sunday + timedelta(days=1), sunday + timedelta(days=7), "next week"),
        Period.THIS_MONTH: (today, first_of_next - timedelta(days=1), f"by {_day(first_of_next - timedelta(days=1))}"),
        Period.NEXT_MONTH: (first_of_next, end_of_next, f"in {first_of_next:%B}"),
        Period.ANY: (today, date.max, "in all"),
    }[period]


def _expected(rows: Sequence[InvoiceRow], today: date) -> Answer:
    """The same sum as the dashboard: received, said to be paid, and promised by the end of the month."""
    _, last, _ = _period(Period.THIS_MONTH, today)
    received = sum(row.received for row in rows)
    claimed = sum(row.claimed_amount or 0 for row in rows if row.status == Status.CONFIRMING)
    due = [item for item in _parts(rows) if item[0] <= last]
    promised = sum(amount for _, amount, _ in due)
    parts = [
        f"{format_inr(received)} is received" if received else "",
        f"{format_inr(claimed)} is said to be paid and needs checking" if claimed else "",
        f"{format_inr(promised)} is promised" if promised else "",
    ]
    if not any(parts):
        return Answer(f"Nothing is expected by {_day(last)} yet. No customer has paid or given a date.")
    listed = [
        {**_row(row, f"By {_day(day)}"), "id": f"{row.number}{day}", "amount": amount} for day, amount, row in due
    ]
    total = format_inr(received + claimed + promised)
    return Answer(f"About {total} by {_day(last)}. {join_words(filter(None, parts))}.", listed[:MOST_ROWS])


def _promises(rows: Sequence[InvoiceRow], question: Question, today: date) -> Answer:
    wanted = question.period
    first, last, when = _period(wanted, today)
    due = [item for item in _parts(rows) if first <= item[0] <= last]
    promised = sum(amount for _, amount, _ in due)
    claimed = sum(row.claimed_amount or 0 for row in rows if row.status == Status.CONFIRMING)
    listed = [
        {**_row(row, f"By {_day(day)}"), "id": f"{row.number}{day}", "amount": amount} for day, amount, row in due
    ]
    note = f"Another {format_inr(claimed)} is said to be paid already and needs checking." if claimed else None
    if not due:
        return Answer(f"Nobody has promised a payment {when if when != 'in all' else 'yet'}.", note=note)
    return Answer(
        f"{format_inr(promised)} is promised {when}, in {_count(len(due), 'payment')}.", listed[:MOST_ROWS], note
    )


def _largest(rows: Sequence[InvoiceRow]) -> Answer:
    owed: dict[str, list[InvoiceRow]] = {}
    for row in rows:
        owed.setdefault(row.customer.name, []).append(row)
    ranked = sorted(owed.items(), key=lambda item: -sum(map(_balance, item[1])))
    if not ranked:
        return Answer("Nobody owes anything.")
    name, theirs = ranked[0]
    listed: list[Json] = [
        {
            "id": customer,
            "title": customer,
            "detail": join_words(row.number for row in group),
            "amount": sum(map(_balance, group)),
            "status": None,
            "href": f"/customers/{group[0].customer.slug}",
        }
        for customer, group in ranked[:MOST_ROWS]
    ]
    return Answer(f"{name} owes the most, {_total(theirs)} of the {_total(rows)} that is open.", listed)


async def _unmatched(session: AsyncSession) -> Answer:
    waiting = [item for item in await open_payments(session) if item.suggestion.strength is not Strength.NOT_CUSTOMER]
    if not waiting:
        return Answer("Every bank payment is matched.")
    certain = sum(item.suggestion.strength is Strength.CERTAIN for item in waiting)
    total = format_inr(sum(item.payment.amount for item in waiting))
    listed: list[Json] = [
        {
            "id": item.payment.id,
            "title": item.payment.narration,
            "detail": item.suggestion.summary,
            "amount": item.payment.amount,
            "status": None,
            "href": f"/payments/{item.payment.id}",
        }
        for item in sorted(waiting, key=lambda item: -item.payment.amount)[:MOST_ROWS]
    ]
    text = (
        f"{_count(len(waiting), 'payment')} worth {total} {_is(waiting)} not matched yet. I am certain about {certain}."
    )
    return Answer(text, listed, link={"label": "Open Payments", "href": "/payments"})


async def _recent(session: AsyncSession) -> Answer:
    rows = await session.execute(
        select(EventRow, CustomerRow.name)
        .outerjoin(CustomerRow, CustomerRow.id == EventRow.customer_id)
        .order_by(EventRow.id.desc())
        .limit(MOST_ROWS)
    )
    listed: list[Json] = [
        {
            "id": str(event.id),
            "title": f"{event.title}{f', {name}' if name else ''}",
            "detail": event.reason,
            "amount": None,
            "status": None,
            "href": f"/invoices/{event.invoice_no}" if event.invoice_no else "/activity",
        }
        for event, name in rows
    ]
    if not listed:
        return Answer("Nothing has happened yet. Start chasing and I will keep a record.")
    return Answer("Here is the latest.", listed, link={"label": "See all activity", "href": "/activity"})
