"""Moves the playbook forward: sends what is due, spots silence and checks promises."""

from datetime import UTC, datetime
from secrets import token_hex

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from followup.db.clock import load_clock
from followup.db.invoices import save_decision, to_domain
from followup.db.queue import add_job
from followup.db.tables import EmailRow, InvoiceRow, ReplyRow, SuppressedAddressRow
from followup.domain.decide import Rules, decide
from followup.domain.invoice import AddressBlocked, Decision, Happening, Timer, TimerFired

from .context import Context
from .playbooks import rules_for

BATCH = 50


async def fire_due_timers(context: Context) -> int:
    """Handle one batch of invoices whose time has come. Safe to run in any number of workers at once."""
    async with context.sessions.begin() as session:
        now = (await load_clock(session)).at(datetime.now(UTC))
        email_on_its_way = exists().where(
            EmailRow.invoice_no == InvoiceRow.number, EmailRow.status.in_(("queued", "sending"))
        )
        # Never chase someone whose reply is already here and only waiting to be read.
        unread_reply = exists().where(ReplyRow.customer_id == InvoiceRow.customer_id, ReplyRow.status == "waiting")
        due = await session.scalars(
            select(InvoiceRow)
            .where(InvoiceRow.next_at <= now, ~email_on_its_way, ~unread_reply)
            .order_by(InvoiceRow.next_at)
            .limit(BATCH)
            .with_for_update(of=InvoiceRow, skip_locked=True)
        )
        rows = list(due)
        blocked = await suppressed(session, {row.customer.email for row in rows})
        rules = await rules_for(session, context, {row.customer.slug for row in rows})
        for row in rows:
            happening: Happening = TimerFired()
            if row.next_timer == Timer.SEND_STEP and row.customer.email in blocked:
                happening = AddressBlocked(f"{row.customer.email} asked us to stop, so nothing was sent")
            own_rules = rules[row.customer.slug]
            decision = decide(to_domain(row), happening, now, own_rules)
            if decision.send_step:
                queue_email(session, own_rules, row, decision, now)
            else:
                save_decision(session, row, decision, now=now, kind="status_changed", actor="agent")
        return len(rows)


async def next_due_at(session: AsyncSession) -> datetime | None:
    """The business time of the next timer."""
    return await session.scalar(select(func.min(InvoiceRow.next_at)))


async def suppressed(session: AsyncSession, addresses: set[str]) -> set[str]:
    query = select(SuppressedAddressRow.address).where(SuppressedAddressRow.address.in_(addresses))
    return set(await session.scalars(query))


def queue_email(session: AsyncSession, rules: Rules, row: InvoiceRow, decision: Decision, now: datetime) -> None:
    """Record the step and put its email in the outbox, in one transaction. The log is written once it is sent."""
    assert decision.send_step
    step = rules.playbook.step(decision.send_step)
    subject, body = step.write(
        invoice_no=row.number,
        contact_name=row.customer.contact_name,
        amount=decision.invoice.balance,
        due_on=row.due_on,
    )
    save_decision(session, row, decision, now=now, kind="status_changed", actor="agent", log=False)
    email = EmailRow(
        invoice_no=row.number,
        cycle=row.cycle,
        step=step.number,
        step_name=step.name,
        step_day=step.day,
        to_address=row.customer.email,
        subject=subject,
        body=body,
        # Kept in the outbox, so a retry carries the same id and can be recognised.
        message_id=f"<{row.number.lower()}.{row.cycle}.{step.number}.{token_hex(6)}@followup.local>",
        business_at=now,
    )
    session.add(email)
    add_job(session, "send_email", {"invoice_no": row.number, "cycle": row.cycle, "step": step.number})
