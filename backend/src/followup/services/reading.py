"""Reads a stored reply and acts on it."""

from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from followup.agent.groq import ModelMisconfigured
from followup.agent.interpret import InvoiceClaim, claims_from
from followup.agent.prompt import Email, OpenInvoice
from followup.agent.reader import AllModelsBusy, Attempt, Reader, ReadResult, Source
from followup.db.clock import business_now
from followup.db.events import add_event
from followup.db.invoices import save_decision, to_domain
from followup.db.queue import Job, TryLater
from followup.db.tables import AttemptRow, InvoiceRow, ReplyRow, StatementRow, SuppressedAddressRow
from followup.domain.clock import business_date
from followup.domain.decide import decide
from followup.domain.invoice import FINISHED, AddressBlocked, CouldNotRead, CustomerReplied, Happening, Status

from .context import Context
from .lessons import mark_used, notes_for

#: How long Groq can be out of reach before a person is asked to read the email instead.
GIVE_UP_AFTER = timedelta(minutes=30)


async def read_reply(context: Context, reader: Reader, job: Job) -> None:
    async with context.sessions() as session:
        reply = await session.get_one(ReplyRow, UUID(job.payload["reply_id"]))
        if reply.status != "waiting":
            return
        notes = await notes_for(session, reply.customer_id)
        email = await describe(session, reply)

    try:
        result = await reader.read(email)
    except AllModelsBusy as busy:
        if datetime.now(UTC) - reply.received_at < GIVE_UP_AFTER:
            raise TryLater(busy.retry_after, "Every Groq model is busy") from busy
        result = ReadResult(None, busy.attempts, "The AI model could not be reached for 30 minutes")
    except ModelMisconfigured as error:
        result = ReadResult(None, (), str(error))

    # The model call is over, so no lock is ever held while waiting for the network.
    async with context.sessions.begin() as session:
        await _act(session, context, reply.id, email, result)
        if result.reading and result.attempts and result.attempts[-1].source != Source.SHORTCUT:
            await mark_used(session, [note.id for note in notes])


async def _act(session: AsyncSession, context: Context, reply_id: UUID, email: Email, result: ReadResult) -> None:
    reply = await session.get_one(ReplyRow, reply_id, with_for_update=True)
    if reply.status != "waiting":
        return
    now = await business_now(session)
    reply.read_at = datetime.now(UTC)
    session.add_all(_attempt_row(reply.id, attempt) for attempt in result.attempts)
    invoices = {row.number: row for row in await _invoices_of(session, reply, lock=True)}

    claims = claims_from(result.reading, email) if result.reading else []
    if claims:
        reply.status = "read"
        for item in claims:
            await _apply(session, context, reply, invoices, item, now)
        return

    problem = result.problem or "The email is not about any invoice we know"
    row = invoices.get(reply.invoice_no or "")
    if row is None:
        reply.status = "unmatched"
        add_event(
            session, kind="reply_read", actor="agent", title="Needs a person", reason=problem, now=now,
            customer_id=reply.customer_id, reply_id=reply.id,
        )  # fmt: skip
        return
    reply.status = "person"
    _decide(session, context, row, CouldNotRead(problem), reply, now)


async def _apply(
    session: AsyncSession,
    context: Context,
    reply: ReplyRow,
    invoices: dict[str, InvoiceRow],
    item: InvoiceClaim,
    now: datetime,
) -> None:
    row = invoices[item.invoice]
    claim, statement = item.claim, item.statement
    await session.execute(
        insert(StatementRow)
        .values(
            reply_id=reply.id,
            invoice_no=row.number,
            kind=claim.kind,
            topic=statement.topic,
            summary=claim.summary,
            quote=statement.quote,
            details={
                "paid_amount": statement.paid_amount,
                "payment_reference": statement.payment_reference,
                "depends_on": claim.depends_on,
                "new_contact": statement.new_contact,
            },
        )
        .on_conflict_do_nothing()
    )
    _decide(session, context, row, CustomerReplied(claim), reply, now)
    if claim.wants_to_stop:
        await _stop_all(session, context, row, invoices, reply, now)


async def _stop_all(
    session: AsyncSession,
    context: Context,
    row: InvoiceRow,
    invoices: dict[str, InvoiceRow],
    reply: ReplyRow,
    now: datetime,
) -> None:
    """The request is about the address, so it covers every invoice that uses it."""
    address = row.customer.email
    blocked = insert(SuppressedAddressRow).values(address=address, reason=f"Asked us to stop, replying to {row.number}")
    await session.execute(blocked.on_conflict_do_nothing())
    for other in invoices.values():
        if other is not row and other.status == Status.CHASING:
            happening = AddressBlocked(f"{address} asked us to stop in a reply about {row.number}")
            _decide(session, context, other, happening, reply, now)


def _decide(
    session: AsyncSession, context: Context, row: InvoiceRow, happening: Happening, reply: ReplyRow, now: datetime
) -> None:
    decision = decide(to_domain(row), happening, now, context.rules)
    row.last_reply_id = reply.id
    save_decision(session, row, decision, now=now, kind="reply_read", actor="agent", reply_id=reply.id)


async def _invoices_of(session: AsyncSession, reply: ReplyRow, *, lock: bool = False) -> Sequence[InvoiceRow]:
    """The customer's open invoices, and the one being answered even if it is finished."""
    query = (
        select(InvoiceRow)
        .where(
            InvoiceRow.customer_id == reply.customer_id,
            or_(InvoiceRow.status.not_in(FINISHED), InvoiceRow.number == reply.invoice_no),
        )
        .order_by(InvoiceRow.number)
    )
    if lock:
        query = query.with_for_update(of=InvoiceRow).execution_options(populate_existing=True)
    return (await session.scalars(query)).all()


async def describe(session: AsyncSession, reply: ReplyRow) -> Email:
    """Everything the reader is told about one reply."""
    notes = await notes_for(session, reply.customer_id)
    return _describe(reply, await _invoices_of(session, reply), tuple(note.text for note in notes))


def _describe(reply: ReplyRow, invoices: Sequence[InvoiceRow], notes: tuple[str, ...]) -> Email:
    return Email(
        text=reply.text,
        subject=reply.subject,
        received_on=business_date(reply.business_at),
        replying_to=reply.invoice_no,
        invoices=tuple(
            OpenInvoice(
                number=row.number,
                balance=row.amount - row.received - row.credited,
                due_on=row.due_on,
                promised_on=tuple(date.fromisoformat(part["due_on"]) for part in row.promise),
            )
            for row in invoices
        ),
        automatic=reply.automatic,
        attachments=tuple(reply.attachments),
        notes=notes,
    )


def _attempt_row(reply_id: UUID, attempt: Attempt) -> AttemptRow:
    return AttemptRow(
        reply_id=reply_id,
        source=attempt.source,
        model=attempt.model,
        accepted=attempt.accepted,
        checks=[{"name": item.name, "passed": item.passed, "detail": item.detail} for item in attempt.checks],
        reading=attempt.reading.model_dump(mode="json") if attempt.reading else None,
        error=attempt.error,
        latency_ms=attempt.latency_ms,
        input_tokens=attempt.usage.input_tokens,
        cached_tokens=attempt.usage.cached_tokens,
        output_tokens=attempt.usage.output_tokens,
        cost_usd=attempt.cost_usd,
    )
