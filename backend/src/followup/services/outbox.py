"""Sends what is in the outbox.

Two transactions with the network call between them. The first claims the email, the second records the
result. If the process dies in the middle, the row still says `sending`, and the next attempt looks in the sent
folder before it sends again.
"""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from fnmatch import fnmatch

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from followup.db.clock import business_now
from followup.db.events import add_event
from followup.db.invoices import save_decision, to_domain
from followup.db.queue import Job, TryLater
from followup.db.tables import EmailRow, InvoiceRow
from followup.domain.decide import decide
from followup.domain.invoice import AddressBlocked, CouldNotRead, Happening, Status
from followup.mail.message import Outgoing, build
from followup.mail.smtp import MailRejected, Sender

from .chasing import suppressed
from .context import Context

type WasSent = Callable[[str], Awaitable[bool]]


async def send_email(context: Context, sender: Sender, was_sent: WasSent, job: Job) -> None:
    async with context.sessions.begin() as session:
        email = await _load(session, job)
        if email.status not in {"queued", "sending"}:
            return
        invoice = await session.get_one(InvoiceRow, email.invoice_no, with_for_update=True)
        now = await business_now(session)
        if stopped := await _reason_not_to_send(session, context, email, invoice):
            happening, why = stopped
            email.status = "cancelled"
            email.problem = why
            if happening:
                decision = decide(to_domain(invoice), happening, now, context.rules)
                save_decision(session, invoice, decision, now=now, kind="email_failed", actor="agent")
            else:
                _log(session, email, invoice, now, "email_failed", f"{email.step_name} not sent", why)
            return
        await _respect_daily_limit(session, context)
        interrupted = email.status == "sending"
        email.status = "sending"
        outgoing = await _compose(session, context, email, invoice)

    if not (interrupted and await was_sent(email.message_id)):
        try:
            await sender.send(build(outgoing, datetime.now(UTC)))
        except MailRejected as error:
            await _record_rejection(context, job, str(error))
            return

    async with context.sessions.begin() as session:
        email = await _load(session, job)
        email.status = "sent"
        email.sent_at = datetime.now(UTC)
        email.problem = None
        invoice = await session.get_one(InvoiceRow, email.invoice_no)
        now = await business_now(session)
        _log(
            session,
            email,
            invoice,
            now,
            "email_sent",
            f"{email.step_name} sent",
            f"Day {email.step_day} of the playbook",
        )


async def _load(session: AsyncSession, job: Job) -> EmailRow:
    query = select(EmailRow).where(
        EmailRow.invoice_no == job.payload["invoice_no"],
        EmailRow.cycle == job.payload["cycle"],
        EmailRow.step == job.payload["step"],
    )
    return (await session.execute(query.with_for_update())).scalar_one()


async def _reason_not_to_send(
    session: AsyncSession, context: Context, email: EmailRow, invoice: InvoiceRow
) -> tuple[Happening | None, str] | None:
    """The world may have moved on since this email was queued, so everything is checked again."""
    if invoice.status != Status.CHASING or invoice.cycle != email.cycle:
        return None, "The invoice changed before the email went out"
    if await suppressed(session, {email.to_address}):
        why = f"{email.to_address} asked us to stop, so nothing was sent"
        return AddressBlocked(why), why
    allowed = context.settings.allowed_recipients
    if not any(fnmatch(email.to_address, pattern) for pattern in allowed):
        why = f"{email.to_address} is not on the list of allowed recipients, so nothing was sent"
        return CouldNotRead(why), why
    return None


async def _respect_daily_limit(session: AsyncSession, context: Context) -> None:
    since = datetime.now(UTC) - timedelta(days=1)
    sent = await session.scalar(select(func.count()).select_from(EmailRow).where(EmailRow.sent_at > since))
    if (sent or 0) >= context.settings.emails_per_day:
        raise TryLater(900, "The daily email limit is reached")


async def _compose(session: AsyncSession, context: Context, email: EmailRow, invoice: InvoiceRow) -> Outgoing:
    earlier = await session.scalars(
        select(EmailRow.message_id)
        .where(EmailRow.invoice_no == email.invoice_no, EmailRow.status == "sent")
        .order_by(EmailRow.sent_at)
    )
    settings = context.settings
    return Outgoing(
        message_id=email.message_id,
        from_name=settings.sender_name,
        from_address=settings.agent_mail.address,
        to_name=invoice.customer.contact_name,
        to_address=email.to_address,
        subject=email.subject,
        body=email.body,
        references=tuple(earlier),
    )


async def _record_rejection(context: Context, job: Job, problem: str) -> None:
    async with context.sessions.begin() as session:
        email = await _load(session, job)
        email.status = "failed"
        email.problem = problem
        invoice = await session.get_one(InvoiceRow, email.invoice_no, with_for_update=True)
        now = await business_now(session)
        decision = decide(to_domain(invoice), CouldNotRead(problem), now, context.rules)
        save_decision(session, invoice, decision, now=now, kind="email_failed", actor="agent")


def _log(
    session: AsyncSession, email: EmailRow, invoice: InvoiceRow, now: datetime, kind: str, title: str, reason: str
) -> None:
    add_event(
        session, kind=kind, actor="agent", title=title, reason=reason, now=now, invoice=invoice, email_id=email.id,
        status_before=invoice.status,
    )  # fmt: skip
