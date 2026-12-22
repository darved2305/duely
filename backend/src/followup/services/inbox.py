"""Takes in new mail: stores it, works out who it is from, and queues it to be read."""

from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from followup.db.clock import business_now
from followup.db.events import CHANGED, add_event, notify
from followup.db.invoices import save_decision, to_domain
from followup.db.queue import add_job
from followup.db.tables import CustomerRow, EmailRow, InvoiceRow, MailboxCursorRow, ReplyRow
from followup.domain.decide import decide
from followup.domain.invoice import CouldNotRead
from followup.mail.matching import Known, Match, match, numbers_in, without_tag
from followup.mail.message import Incoming, parse

from .context import Context


async def receive(context: Context, raw: bytes, *, mailbox: str, uid: int, uid_validity: int) -> None:
    """Store one email and move the cursor past it, together. A crash in between repeats the email, and the
    unique Message-ID turns the repeat into nothing."""
    incoming = parse(raw)
    async with context.sessions.begin() as session:
        await session.merge(MailboxCursorRow(mailbox=mailbox, uid_validity=uid_validity, last_uid=uid))
        if incoming.from_address == context.settings.agent_mail.address.lower():
            return
        found = await _match(session, incoming)
        if found is None and (incoming.bulk or incoming.automatic or incoming.bounced):
            return
        now = await business_now(session)
        reply = _to_row(incoming, found, now)
        fresh = await session.scalar(
            insert(ReplyRow)
            .values(**reply)
            .on_conflict_do_nothing(index_elements=["message_id"])
            .returning(ReplyRow.id)
        )
        if fresh is None:
            return
        row = await session.get_one(ReplyRow, fresh)
        if found is None:
            _log_unmatched(session, row, now)
        elif incoming.bounced:
            await _bounced(session, context, row, now)
        else:
            queue_reading(session, row)


def queue_reading(session: AsyncSession, reply: ReplyRow) -> None:
    """One lane for each customer: "the other one" only makes sense after the first reply has been read."""
    reply.status = "waiting"
    add_job(session, "read_reply", {"reply_id": str(reply.id)}, lane=f"customer:{reply.customer_id}")
    # The page shows the email at once, before anything has read it.
    notify(session, CHANGED)


async def cursor(context: Context, mailbox: str) -> MailboxCursorRow | None:
    async with context.sessions() as session:
        return await session.get(MailboxCursorRow, mailbox)


async def set_cursor(context: Context, mailbox: str, uid_validity: int, uid: int) -> None:
    async with context.sessions.begin() as session:
        await session.merge(MailboxCursorRow(mailbox=mailbox, uid_validity=uid_validity, last_uid=uid))


async def _match(session: AsyncSession, incoming: Incoming) -> Match | None:
    named = numbers_in(f"{incoming.subject} {incoming.text}")
    sent = await session.execute(
        select(EmailRow.message_id, EmailRow.invoice_no).where(EmailRow.message_id.in_(incoming.references))
    )
    sent_by_id = dict(sent.all())
    wanted = {*named, *sent_by_id.values()}
    owners = await session.execute(
        select(InvoiceRow.number, InvoiceRow.customer_id).where(InvoiceRow.number.in_(wanted))
    )
    user, _, domain = without_tag(incoming.from_address).partition("@")
    addresses = await session.execute(
        select(CustomerRow.email, CustomerRow.id).where(
            or_(
                CustomerRow.email == incoming.from_address,
                CustomerRow.email.startswith(f"{user}+", autoescape=True) & CustomerRow.email.endswith(f"@{domain}"),
            )
        )
    )
    known = Known(
        sent=sent_by_id,
        invoices=dict(owners.all()),
        addresses=dict(addresses.all()),
    )
    return match(
        references=incoming.references,
        subject=incoming.subject,
        text=incoming.text,
        sender=incoming.from_address,
        known=known,
    )


def _to_row(incoming: Incoming, found: Match | None, now: datetime) -> dict[str, object]:
    return {
        "message_id": incoming.message_id,
        "from_address": incoming.from_address,
        "subject": incoming.subject,
        "text": incoming.text,
        "attachments": list(incoming.attachments),
        "automatic": incoming.automatic,
        "customer_id": found.customer_id if found else None,
        "invoice_no": found.invoice_no if found else None,
        "matched_by": found.evidence if found else None,
        "status": "waiting" if found else "unmatched",
        "business_at": now,
    }


def _log_unmatched(session: AsyncSession, reply: ReplyRow, now: datetime) -> None:
    add_event(
        session,
        kind="reply_read",
        actor="customer",
        title="Email from someone unknown",
        reason=f"{reply.from_address} is not a customer and did not answer one of our emails",
        now=now,
        reply_id=reply.id,
    )


async def _bounced(session: AsyncSession, context: Context, reply: ReplyRow, now: datetime) -> None:
    reply.status = "person"
    if reply.invoice_no is None:
        return
    invoice = await session.get_one(InvoiceRow, reply.invoice_no, with_for_update=True)
    reason = f"The email to {invoice.customer.email} could not be delivered"
    decision = decide(to_domain(invoice), CouldNotRead(reason), now, context.rules)
    invoice.last_reply_id = reply.id
    save_decision(session, invoice, decision, now=now, kind="email_failed", actor="agent", reply_id=reply.id)
