"""Moves invoices between the database and the pure rules."""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from followup.domain.invoice import Decision, Invoice, PromisePart, Status, Timer

from .events import add_event
from .tables import InvoiceRow


def to_domain(row: InvoiceRow) -> Invoice:
    return Invoice(
        number=row.number,
        amount=row.amount,
        due_on=row.due_on,
        status=Status(row.status),
        received=row.received,
        credited=row.credited,
        cycle=row.cycle,
        steps_sent=row.steps_sent,
        chasing_since=row.chasing_since,
        next_timer=Timer(row.next_timer) if row.next_timer else None,
        next_at=row.next_at,
        promise=tuple(_part(item) for item in row.promise),
        vague_replies=row.vague_replies,
        claimed_amount=row.claimed_amount,
    )


def _part(item: dict[str, Any]) -> PromisePart:
    return PromisePart(date.fromisoformat(item["due_on"]), item["amount"], item["is_estimate"])


def save_decision(
    session: AsyncSession,
    row: InvoiceRow,
    decision: Decision,
    *,
    now: datetime,
    kind: str,
    actor: str,
    reply_id: UUID | None = None,
    log: bool = True,
) -> None:
    """Write the new state and the reason for it, together or not at all."""
    after = decision.invoice
    before = row.status
    if after.status != before or after.cycle != row.cycle:
        row.status_since = now
    row.status = after.status
    row.received = after.received
    row.credited = after.credited
    row.cycle = after.cycle
    row.steps_sent = after.steps_sent
    row.chasing_since = after.chasing_since
    row.next_timer = after.next_timer
    row.next_at = after.next_at
    row.promise = [
        {"due_on": part.due_on.isoformat(), "amount": part.amount, "is_estimate": part.is_estimate}
        for part in after.promise
    ]
    row.vague_replies = after.vague_replies
    row.claimed_amount = after.claimed_amount
    if log:
        row.reason = decision.reason
        add_event(
            session,
            kind=kind,
            actor=actor,
            title=decision.title,
            reason=decision.reason,
            now=now,
            invoice=row,
            reply_id=reply_id,
            status_before=before,
        )
