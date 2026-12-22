"""What the Replies, Payments, Follow-ups and What it has learned pages read."""

from collections import defaultdict
from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from followup.db.tables import (
    AllocationRow,
    AttemptRow,
    BankPaymentRow,
    CustomerRow,
    InvoiceRow,
    LessonRow,
    ReplyRow,
    StatementRow,
)
from followup.domain.bank import Suggestion, sender_of
from followup.domain.invoice import NEEDS_PERSON

from .bank import Suggested, open_payments, suggestions
from .views import Json, attempt_view, invoice_view, reply_view, statement_view

MOST_REPLIES = 300


async def replies(session: AsyncSession) -> Json:
    rows = await session.execute(
        select(ReplyRow, CustomerRow)
        .outerjoin(CustomerRow, CustomerRow.id == ReplyRow.customer_id)
        .where(ReplyRow.status != "dismissed")
        .order_by(ReplyRow.id.desc())
        .limit(MOST_REPLIES)
    )
    found = rows.all()
    statements, invoices = await _about(session, [reply.id for reply, _ in found])
    return {"items": [_reply(reply, customer, statements[reply.id], invoices) for reply, customer in found]}


async def reply_detail(session: AsyncSession, reply_id: UUID) -> Json | None:
    reply = await session.get(ReplyRow, reply_id)
    if reply is None:
        return None
    customer = await session.get(CustomerRow, reply.customer_id) if reply.customer_id else None
    statements, invoices = await _about(session, [reply.id])
    attempts = await session.scalars(select(AttemptRow).where(AttemptRow.reply_id == reply.id).order_by(AttemptRow.id))
    numbers = [item.invoice_no for item in statements[reply.id]] or ([reply.invoice_no] if reply.invoice_no else [])
    extra = await session.scalars(select(InvoiceRow).where(InvoiceRow.number.in_(numbers)).order_by(InvoiceRow.number))
    return {
        **_reply(reply, customer, statements[reply.id], invoices),
        "attempts": [attempt_view(item) for item in attempts],
        "invoices": [invoice_view(row) for row in extra],
    }


async def _about(
    session: AsyncSession, ids: Sequence[UUID]
) -> tuple[defaultdict[UUID, list[StatementRow]], dict[str, InvoiceRow]]:
    statements: defaultdict[UUID, list[StatementRow]] = defaultdict(list)
    query = select(StatementRow).where(StatementRow.reply_id.in_(ids)).order_by(StatementRow.invoice_no)
    for item in await session.scalars(query):
        statements[item.reply_id].append(item)
    numbers = {item.invoice_no for group in statements.values() for item in group}
    rows = await session.scalars(select(InvoiceRow).where(InvoiceRow.number.in_(numbers)))
    return statements, {row.number: row for row in rows}


def _reply(
    reply: ReplyRow, customer: CustomerRow | None, statements: list[StatementRow], invoices: dict[str, InvoiceRow]
) -> Json:
    waiting = [
        item.invoice_no
        for item in statements
        if invoices[item.invoice_no].status in NEEDS_PERSON and invoices[item.invoice_no].last_reply_id == reply.id
    ]
    return {
        **reply_view(reply),
        "customer": customer.name if customer else None,
        "customer_slug": customer.slug if customer else None,
        "invoice_no": reply.invoice_no,
        "corrected": reply.corrected,
        "statements": [{"invoice_no": item.invoice_no, **statement_view(item)} for item in statements],
        #: The invoices this reply put on a person's desk.
        "waiting": waiting or ([reply.invoice_no or ""] if reply.status in {"person", "unmatched"} else []),
    }


async def payments(session: AsyncSession) -> Json:
    rows = (
        await session.scalars(select(BankPaymentRow).order_by(BankPaymentRow.received_on.desc(), BankPaymentRow.id))
    ).all()
    allocations: defaultdict[str, list[Json]] = defaultdict(list)
    for item in await session.scalars(select(AllocationRow).order_by(AllocationRow.invoice_no)):
        allocations[item.payment_id].append(
            {
                "invoice": item.invoice_no,
                "amount": item.amount,
                "credit": item.credit,
                "credit_reason": item.credit_reason,
            }
        )
    names = {row.id: row for row in await session.scalars(select(CustomerRow))}
    return {"items": [_payment(item, names, allocations[item.payment.id]) for item in await suggestions(session, rows)]}


def _payment(item: Suggested, customers: dict[int, CustomerRow], allocations: list[Json]) -> Json:
    row, suggestion = item.payment, item.suggestion
    decided = customers.get(row.customer_id) if row.customer_id else None
    return {
        "id": row.id,
        "received_on": row.received_on,
        "amount": row.amount,
        "reference": row.reference,
        "narration": row.narration,
        "sender": sender_of(row.narration),
        "status": row.status,
        "version": row.version,
        "customer": decided.name if decided else None,
        "customer_slug": decided.slug if decided else None,
        "allocations": allocations,
        "advance": row.amount - sum(part["amount"] for part in allocations) if row.status == "matched" else 0,
        "suggestion": _suggestion(suggestion, customers) if row.status == "open" else None,
    }


def _suggestion(suggestion: Suggestion, customers: dict[int, CustomerRow]) -> Json:
    customer = customers.get(suggestion.customer_id) if suggestion.customer_id else None
    return {
        "strength": suggestion.strength,
        "summary": suggestion.summary,
        "customer": customer.name if customer else None,
        "customer_slug": customer.slug if customer else None,
        "clues": [{"supports": clue.supports, "text": clue.text} for clue in suggestion.clues],
        "allocations": [
            {"invoice": part.invoice, "amount": part.amount, "credit": part.credit, "credit_reason": part.credit_reason}
            for part in suggestion.allocations
        ],
    }


async def in_the_bank_for(session: AsyncSession, number: str) -> list[Json]:
    """Bank payments that look like they are for one invoice, to check a customer's "already paid" against."""
    names = {row.id: row for row in await session.scalars(select(CustomerRow))}
    return [
        _payment(item, names, [])
        for item in await open_payments(session)
        if any(part.invoice == number for part in item.suggestion.allocations)
    ]


async def lessons(session: AsyncSession) -> Json:
    rows = await session.execute(
        select(LessonRow, CustomerRow)
        .outerjoin(CustomerRow, CustomerRow.id == LessonRow.customer_id)
        .order_by(LessonRow.id.desc())
    )
    return {
        "items": [
            {
                "id": lesson.id,
                "kind": lesson.kind,
                "text": lesson.text,
                "source": lesson.source,
                "times_used": lesson.times_used,
                "customer": customer.name if customer else None,
                "customer_slug": customer.slug if customer else None,
            }
            for lesson, customer in rows
        ]
    }
