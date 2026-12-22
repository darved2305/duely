"""The activity log, and the signal that tells open pages something changed."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from .tables import EventRow, InvoiceRow

CHANGED = "followup_changed"
JOBS = "followup_jobs"
CLOCK = "followup_clock"


def add_event(
    session: AsyncSession,
    *,
    kind: str,
    actor: str,
    title: str,
    reason: str,
    now: datetime,
    invoice: InvoiceRow | None = None,
    customer_id: int | None = None,
    reply_id: UUID | None = None,
    email_id: UUID | None = None,
    status_before: str | None = None,
) -> None:
    session.add(
        EventRow(
            kind=kind,
            actor=actor,
            title=title,
            reason=reason,
            business_at=now,
            invoice_no=invoice.number if invoice else None,
            customer_id=invoice.customer_id if invoice else customer_id,
            reply_id=reply_id,
            email_id=email_id,
            status_before=status_before,
            status_after=invoice.status if invoice else None,
        )
    )
    notify(session, CHANGED)


def notify(session: AsyncSession, channel: str) -> None:
    """Queue a NOTIFY for the end of the transaction. Listeners hear nothing if it rolls back."""
    session.sync_session.info.setdefault("notify", set()).add(channel)


@event.listens_for(Session, "before_commit")
def _send_notifications(session: Session) -> None:
    for channel in sorted(session.info.pop("notify", ())):
        session.execute(text("select pg_notify(:channel, '')"), {"channel": channel})


@event.listens_for(Session, "after_rollback")
def _forget_notifications(session: Session) -> None:
    session.info.pop("notify", None)
