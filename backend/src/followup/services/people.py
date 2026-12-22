"""What a person can do: decide a case, start chasing, correct a contact or sort a stray email."""

import json
from datetime import UTC, date, datetime, time
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from followup.db.clock import business_now, load_clock, save_clock
from followup.db.events import add_event
from followup.db.invoices import save_decision, to_domain
from followup.db.tables import EventRow, IdempotencyRow, InvoiceRow, ReplyRow, SuppressedAddressRow
from followup.domain.clock import IST
from followup.domain.decide import decide
from followup.domain.invoice import NEEDS_PERSON, Happening, NotAllowed, ResumeChasing, StartChasing, Status

from .context import Context
from .inbox import queue_reading

WORKDAY_STARTS = time(9, 30)


class Conflict(Exception):
    """Someone or something else changed this first."""


async def act(
    context: Context, number: str, happening: Happening, *, version: int | None = None, key: str | None = None
) -> None:
    async with context.sessions.begin() as session:
        if key and not await _first_time(session, key, f"{number} {happening}"):
            return
        row = await session.get(InvoiceRow, number, with_for_update=True)
        if row is None:
            raise LookupError(f"There is no invoice {number}")
        if version is not None and row.version != version:
            raise Conflict(f"{number} changed while you were looking at it. Check it again")
        if isinstance(happening, ResumeChasing) and row.status == Status.OPTED_OUT:
            # Resuming is an explicit choice to write to this address again.
            await session.execute(
                delete(SuppressedAddressRow).where(SuppressedAddressRow.address == row.customer.email)
            )
        now = await business_now(session)
        decision = decide(to_domain(row), happening, now, context.rules)
        save_decision(session, row, decision, now=now, kind="person_acted", actor="person")


async def start_chasing(context: Context, numbers: list[str] | None = None, *, on: date | None = None) -> int:
    """Start the given invoices, or every invoice that has not been started. Invoices picked by name that are
    waiting for a person start again."""
    async with context.sessions.begin() as session:
        query = select(InvoiceRow).where(InvoiceRow.status == Status.NOT_STARTED).order_by(InvoiceRow.number)
        if numbers is not None:
            startable = {Status.NOT_STARTED, *NEEDS_PERSON} - {Status.OPTED_OUT}
            query = (
                select(InvoiceRow)
                .where(InvoiceRow.number.in_(numbers), InvoiceRow.status.in_(startable))
                .order_by(InvoiceRow.number)
            )
        rows = (await session.scalars(query.with_for_update(of=InvoiceRow))).all()
        await _start_clock(session)
        now = await business_now(session)
        at = datetime.combine(on, WORKDAY_STARTS, tzinfo=IST) if on else None
        for row in rows:
            fresh = row.status == Status.NOT_STARTED
            happening: Happening = StartChasing(at) if fresh else ResumeChasing()
            decision = decide(to_domain(row), happening, now, context.rules)
            save_decision(session, row, decision, now=now, kind="status_changed", actor="person")
        return len(rows)


async def _start_clock(session: AsyncSession) -> None:
    """Time stands still until the first chase. After that, pausing is up to people."""
    clock = await load_clock(session, lock=True)
    if clock.paused and await session.scalar(select(EventRow.id).limit(1)) is None:
        await save_clock(session, clock.changed(datetime.now(UTC), paused=False))


async def change_contact(context: Context, number: str, address: str) -> None:
    """Never done by the agent. A request to use a new address is how invoice fraud starts."""
    async with context.sessions.begin() as session:
        row = await session.get(InvoiceRow, number, with_for_update=True)
        if row is None:
            raise LookupError(f"There is no invoice {number}")
        before, row.customer.email = row.customer.email, address.lower()
        now = await business_now(session)
        add_event(
            session, kind="person_acted", actor="person", title="Contact address changed",
            reason=f"{row.customer.name} now gets email at {address.lower()} instead of {before}", now=now,
            invoice=row, status_before=row.status,
        )  # fmt: skip


async def assign_reply(context: Context, reply_id: UUID, number: str) -> None:
    async with context.sessions.begin() as session:
        reply = await _stray(session, reply_id)
        row = await session.get(InvoiceRow, number)
        if row is None:
            raise LookupError(f"There is no invoice {number}")
        reply.customer_id = row.customer_id
        reply.invoice_no = row.number
        reply.matched_by = "Chosen by a person"
        queue_reading(session, reply)
        now = await business_now(session)
        add_event(
            session, kind="person_acted", actor="person", title="Email matched by hand",
            reason=f"The email from {reply.from_address} is about {number}", now=now, invoice=row, reply_id=reply.id,
            status_before=row.status,
        )  # fmt: skip


async def dismiss_reply(context: Context, reply_id: UUID) -> None:
    async with context.sessions.begin() as session:
        reply = await _stray(session, reply_id)
        reply.status = "dismissed"
        now = await business_now(session)
        add_event(
            session, kind="person_acted", actor="person", title="Email dismissed",
            reason=f"The email from {reply.from_address} is not about an invoice", now=now, reply_id=reply.id,
        )  # fmt: skip


async def _stray(session: AsyncSession, reply_id: UUID) -> ReplyRow:
    reply = await session.get(ReplyRow, reply_id, with_for_update=True)
    if reply is None:
        raise LookupError("There is no such email")
    if reply.status != "unmatched":
        raise NotAllowed("This email has already been dealt with")
    return reply


async def _first_time(session: AsyncSession, key: str, request: str) -> bool:
    """True the first time a key is seen. The insert waits for a twin request that is still running."""
    request = json.dumps(request)
    done = await session.scalar(
        insert(IdempotencyRow).values(key=key, request=request).on_conflict_do_nothing().returning(IdempotencyRow.key)
    )
    if done:
        return True
    earlier = await session.get_one(IdempotencyRow, key)
    if earlier.request != request:
        raise Conflict("This key was already used for a different action")
    return False
