"""Two weeks of work, so the app can be shown with something in it.

Nothing is written into the invoices by hand. The clock is moved to each moment, the running agent sends real
emails, the customers answer with the sample replies, and a person matches payments and settles cases.
Whatever the pages show afterwards happened the same way it would for real.

The 20 customers in data/ are joined by 20 more from data/demo, so the pages look like a working company's.
They are only loaded here, never by `followup load`.

Reading 75 replies uses most of a day of Groq's free plan, so answers are kept in demo_readings.json. A reply
Groq has not read yet is read from demo_answers.json, which was written by hand. `followup demo --live` lets
Groq read everything.
"""

import asyncio
import imaplib
import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from followup.agent.reader import cache_key
from followup.db.clock import load_clock, save_clock
from followup.db.tables import (
    BankPaymentRow,
    CachedReadingRow,
    CustomerRow,
    EmailRow,
    EventRow,
    InvoiceRow,
    ReplyRow,
)
from followup.domain.clock import IST, SECONDS_PER_DAY, Clock
from followup.domain.invoice import DisputeResolved, Happening, PaymentNotReceived
from followup.mail.imap import Inbox, InboxError
from followup.mail.smtp import Sender
from followup.services import people, views
from followup.services.bank import match_payment, suggestions
from followup.services.context import Context
from followup.services.importing import import_invoices, import_payments
from followup.services.lessons import READING, teach_by_hand
from followup.services.reading import describe

from .customers import Received, Script, answer, emails_from_agent, load_scripts

#: Groq's free plan can make the agent wait a while.
LONGEST_WAIT = 3 * 3600
type Saved = dict[str, Any]
BY_HAND = "written by hand"
#: The bank calls Coastal Cold Chain “CCC Logistics”, which is worth remembering.
TEACHES_A_NAME = {"P05"}


@dataclass(frozen=True, slots=True)
class Moment:
    at: datetime
    #: Invoices to start chasing. An empty string means every other one.
    start: tuple[str, ...] = ()
    #: Numbers from sample_replies.md.
    replies: tuple[int, ...] = ()
    #: Ids from bank_payments.csv, matched the way the agent suggests.
    payments: tuple[str, ...] = ()
    decisions: tuple[tuple[str, Happening], ...] = ()


def _at(day: int, hour: int, minute: int) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=IST).astimezone(UTC)


FIRST_DAY = _at(15, 9, 30)
_FIRST_GROUP = tuple(f"INV-{number}" for number in (
    105, 106, 108, 115, 120, 127, 130, 136, 137, 201, 205, 211, 216, 220, 225, 228, 234, 237, 241,
))  # fmt: skip

#: Some customers never answer, and some payments and cases are left, so there is still something to do on screen.
STORY = (
    Moment(FIRST_DAY, start=_FIRST_GROUP),
    Moment(_at(15, 12, 10), replies=(9, 35, 101, 102)),
    Moment(_at(16, 10, 20), replies=(6, 10, 27, 103, 104)),
    Moment(_at(17, 15, 40), replies=(7, 34, 105, 106)),
    Moment(_at(18, 11, 5), replies=(15, 30, 107, 108)),
    Moment(_at(22, 9, 35), start=("",)),
    Moment(
        _at(22, 11, 20),
        replies=(
            1,
            2,
            3,
            5,
            11,
            12,
            13,
            19,
            21,
            24,
            36,
            38,
            109,
            110,
            111,
            112,
            113,
            114,
            115,
            116,
            117,
            118,
            119,
            120,
        ),
    ),
    Moment(
        _at(23, 10, 40),
        replies=(4, 14, 16, 17, 23, 26, 28, 32, 33, 39, 41, 121, 122, 123, 124, 125, 126, 127, 128, 129),
    ),
    Moment(_at(24, 15, 10), replies=(8, 18, 22, 25, 29, 40, 130, 131, 132, 133, 134, 135, 136, 137)),
    Moment(
        _at(24, 17, 30),
        payments=(
            "P05",
            "P06",
            "P07",
            "P08",
            "P11",
            "P13",
            "P15",
            "P17",
            "P18",
            "P19",
            "P20",
            "P21",
            "P22",
            "P23",
            "P24",
            "P25",
            "P26",
            "P27",
            "P28",
            "P29",
            "P30",
        ),
    ),
    Moment(
        _at(24, 17, 50),
        decisions=(
            ("INV-103", PaymentNotReceived("Nothing like it on the December statement")),
            ("INV-123", DisputeResolved(4_321, "40 of 500 units were short")),
            ("INV-212", DisputeResolved(31_450, "3 of 15 gearboxes came back")),
        ),
    ),
    Moment(_at(25, 11, 0)),
    Moment(_at(29, 10, 30)),
)


def _ending_today() -> tuple[Moment, ...]:
    """The same work, finished by the morning of 24 December, so the clock can then keep real time.

    The first group starts four days earlier, which leaves time for the playbook to run out on some of them.
    """
    sooner = {
        _at(15, 9, 30): _at(11, 9, 30),
        _at(24, 15, 10): _at(24, 9, 35),
        _at(24, 17, 30): _at(24, 10, 0),
        _at(24, 17, 50): _at(24, 10, 5),
    }
    told = [replace(moment, at=sooner.get(moment.at, moment.at)) for moment in STORY if moment.at < _at(25, 0, 0)]
    # Nobody does anything here. The agent sends its follow-ups and notices who stayed silent.
    quiet = [Moment(_at(day, 9, 35)) for day in (14, 21)]
    return tuple(sorted([*told, *quiet], key=lambda moment: moment.at))


class CannotTell(Exception):
    """The story needs a running agent and a fresh start."""


async def tell(context: Context, say: Callable[[str], None], by_hand: dict[int, Saved], *, today: bool = False) -> None:
    await _one_worker(context)
    async with context.sessions() as session:
        if await session.scalar(select(EventRow.id).limit(1)):
            raise CannotTell("There is already work in the database. Clear it first with: make reset")

    scripts = {script.number: script for script in load_scripts(context.settings.data_dir / "sample_replies.md")}
    scripts |= await _more_customers(context)
    sender = Sender(context.settings.customer_mail, connections=1)
    try:
        for moment in _ending_today() if today else STORY:
            await _move_clock(context, moment.at)
            if moment.start:
                started = await people.start_chasing(context, None if "" in moment.start else list(moment.start))
                # Starting the very first chase sets the clock running.
                await _move_clock(context, moment.at + timedelta(minutes=5))
                say(f"{moment.at.astimezone(IST):%-d %B}: started chasing {started} invoices")
            await _settled(context)
            if moment.replies:
                await _customers_answer(context, sender, [scripts[number] for number in moment.replies], by_hand)
                say(f"{moment.at.astimezone(IST):%-d %B}: {len(moment.replies)} replies read")
            for payment_id in moment.payments:
                await _match(context, payment_id)
            for number, happening in moment.decisions:
                await people.act(context, number, happening)
            if moment.payments or moment.decisions:
                done = len(moment.payments) + len(moment.decisions)
                say(f"{moment.at.astimezone(IST):%-d %B}: {done} things decided by a person")
            await _settled(context)
    finally:
        await sender.close()
    await teach_by_hand(
        context, kind=READING, text="“Kal tak” in a reply means “by tomorrow”", customer_slug=None, alias=None
    )
    if today:
        await _keep_real_time(context)


async def _more_customers(context: Context) -> dict[int, Script]:
    folder = context.settings.data_dir / "demo"
    async with context.sessions.begin() as session:
        await import_invoices(session, folder / "invoices.csv", customer_inbox=context.settings.customer_mail.address)
        await import_payments(session, folder / "bank_payments.csv")
    return {
        item["number"]: Script(item["number"], item["customer"], (item["invoice"],), item["text"])
        for item in json.loads((folder / "replies.json").read_text())
    }


async def _one_worker(context: Context) -> None:
    """While a new copy replaces an old one, both run for a moment, each with a mail server of its own."""
    alive = 0
    for _ in range(120):
        async with context.sessions() as session:
            alive = (await views.agent_state(session))["workers"]
        if alive == 1:
            return
        await asyncio.sleep(1 if alive else 0.1)
    if alive == 0:
        raise CannotTell("The agent is not running. Start it with: make up")


async def _move_clock(context: Context, moment: datetime) -> None:
    """Paused, so the demo looks the same whenever it is opened."""
    async with context.sessions.begin() as session:
        speed = (await load_clock(session, lock=True)).seconds_per_day
        await save_clock(session, Clock(datetime.now(UTC), moment, speed, paused=True))


async def _keep_real_time(context: Context) -> None:
    async with context.sessions.begin() as session:
        now = datetime.now(UTC)
        told = (await load_clock(session, lock=True)).at(now)
        await save_clock(session, Clock(now, max(now, told), SECONDS_PER_DAY, paused=False))


async def _settled(context: Context) -> None:
    """Wait until the agent has caught up: nothing due, nothing being sent, nothing unread."""
    async with asyncio.timeout(LONGEST_WAIT):
        while True:
            async with context.sessions() as session:
                now = (await load_clock(session)).at(datetime.now(UTC))
                due = select(func.count()).select_from(InvoiceRow).where(InvoiceRow.next_at <= now)
                sending = select(func.count()).select_from(EmailRow).where(EmailRow.status.in_(("queued", "sending")))
                unread = select(func.count()).select_from(ReplyRow).where(ReplyRow.status == "waiting")
                busy = [await session.scalar(query) for query in (due, sending, unread)]
            if not any(busy):
                return
            await asyncio.sleep(0.2)


async def _customers_inbox(context: Context) -> list[Received]:
    """Everything the agent has sent. A dropped connection is simply opened again."""

    def look() -> list[Received]:
        inbox = Inbox(context.settings.customer_mail)
        try:
            return list(emails_from_agent(inbox, context.settings.agent_mail.address))
        finally:
            inbox.close()

    for wait in (0.5, 1.0, 2.0):
        try:
            return await asyncio.to_thread(look)
        except InboxError, imaplib.IMAP4.error, OSError:
            await asyncio.sleep(wait)
    return await asyncio.to_thread(look)


async def _customers_answer(context: Context, sender: Sender, scripts: list[Script], by_hand: dict[int, Saved]) -> None:
    async with context.sessions() as session:
        rows = await session.execute(
            select(EmailRow.message_id, CustomerRow.email).join_from(EmailRow, InvoiceRow).join(CustomerRow)
        )
        addresses = dict(rows.all())
    received = await _customers_inbox(context)
    # The test inbox may hold emails from an earlier demo. Only this one's are answered.
    latest: dict[str, Received] = {
        item.invoice: item for item in received if str(item.message["Message-ID"]).strip() in addresses
    }
    for script in scripts:
        email = latest[script.invoices[0]].message
        address = addresses[str(email["Message-ID"]).strip()]
        reply = answer(email, script.text, address)
        if script.number in by_hand:
            await _keep_by_hand(context, script, str(reply["Subject"]), address, by_hand[script.number])
        before = await _count_replies(context)
        await sender.send(reply)
        # One at a time, because some replies refer to the one before.
        async with asyncio.timeout(LONGEST_WAIT):
            while await _count_replies(context) == before:  # noqa: ASYNC110
                await asyncio.sleep(0.1)
        await _settled(context)


async def _count_replies(context: Context) -> int:
    async with context.sessions() as session:
        return await session.scalar(select(func.count()).select_from(ReplyRow)) or 0


async def _keep_by_hand(context: Context, script: Script, subject: str, address: str, reading: Saved) -> None:
    """Put a hand-written reading where the reader looks first, unless Groq has already read this email."""
    async with context.sessions.begin() as session:
        customer = await session.scalar(select(CustomerRow).where(CustomerRow.email == address))
        reply = ReplyRow(
            text=script.text, subject=subject, invoice_no=script.invoices[0], attachments=[], automatic=False,
            customer_id=customer.id if customer else None,
            business_at=(await load_clock(session)).at(datetime.now(UTC)),
        )  # fmt: skip
        email = await describe(session, reply)
        row = {"key": cache_key(email), "model": BY_HAND, "reading": reading}
        await session.execute(insert(CachedReadingRow).values(row).on_conflict_do_nothing())


async def _match(context: Context, payment_id: str) -> None:
    async with context.sessions() as session:
        payment = await session.get_one(BankPaymentRow, payment_id)
        [found] = await suggestions(session, [payment])
        customer = await session.get_one(CustomerRow, found.suggestion.customer_id)
    await match_payment(
        context, payment_id, customer_slug=customer.slug, allocations=found.suggestion.allocations,
        version=payment.version, remember=payment_id in TEACHES_A_NAME,
    )  # fmt: skip


async def save_readings(context: Context) -> list[Saved]:
    """What Groq answered, so the story can be told again without asking it."""
    async with context.sessions() as session:
        query = select(CachedReadingRow).where(CachedReadingRow.model != BY_HAND).order_by(CachedReadingRow.key)
        rows = await session.scalars(query)
        return [{"key": row.key, "model": row.model, "reading": row.reading} for row in rows]


async def load_readings(context: Context, saved: list[Saved]) -> None:
    """A saved reading is only used for the same email on the same day with the same prompt. Otherwise Groq reads it."""
    async with context.sessions.begin() as session:
        for item in saved:
            await session.execute(insert(CachedReadingRow).values(**item).on_conflict_do_nothing())
