"""Everything the pages read. Each page is a fixed number of queries, however many invoices there are."""

from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import String, case, cast, desc, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from followup.db.clock import load_clock
from followup.db.tables import (
    AttemptRow,
    BankPaymentRow,
    ClockRow,
    CustomerRow,
    EmailRow,
    EventRow,
    InvoiceRow,
    JobRow,
    ModelBudgetRow,
    ReplyRow,
    StatementRow,
    SuppressedAddressRow,
    WorkerRow,
)
from followup.domain.actions import actions_for
from followup.domain.invoice import NEEDS_PERSON, Status
from followup.worker.liveness import ALIVE_WITHIN

type Json = dict[str, Any]

PAGE = 60
_BALANCE = InvoiceRow.amount - InvoiceRow.received - InvoiceRow.credited


async def revision(session: AsyncSession) -> str:
    """Changes whenever anything a page shows has changed. Used as the ETag."""
    event = await session.scalar(select(func.max(EventRow.id)))
    clock = await session.get(ClockRow, 1)
    # An email that has arrived but has not been read yet has no event. It still has to show.
    unread = select(func.count(), func.max(ReplyRow.received_at)).where(ReplyRow.status == "waiting")
    count, newest = (await session.execute(unread)).one()
    next_try = await session.scalar(
        select(func.max(JobRow.run_at)).where(JobRow.kind == "read_reply", JobRow.status == "waiting")
    )
    return f"{event or 0}-{clock.anchor_real.timestamp() if clock else 0}-{count}-{newest}-{next_try}"


async def overview(session: AsyncSession) -> Json:
    rows = await session.execute(
        select(InvoiceRow.status, func.count(), func.sum(_BALANCE), func.sum(InvoiceRow.received)).group_by(
            InvoiceRow.status
        )
    )
    groups = {status: {"count": count, "balance": int(balance)} for status, count, balance, _ in rows}
    received = await session.scalar(select(func.sum(InvoiceRow.received)))
    unmatched = await session.scalar(
        select(func.count()).select_from(BankPaymentRow).where(BankPaymentRow.status == "open")
    )
    strays = await session.scalar(select(func.count()).select_from(ReplyRow).where(ReplyRow.status == "unmatched"))
    reading = await session.scalar(select(func.count()).select_from(ReplyRow).where(ReplyRow.status == "waiting"))
    waiting = sum(groups[status]["count"] for status in NEEDS_PERSON if status in groups)
    return {
        "statuses": groups,
        "received": int(received or 0),
        "needs_attention": waiting + (strays or 0),
        "reading_now": reading or 0,
        "payments_open": unmatched or 0,
        "clock": clock_view(await load_clock(session)),
    }


async def agent_state(session: AsyncSession) -> Json:
    """Whether the agent is really running. Never cached, because a worker that dies cannot announce it."""
    query = (
        select(WorkerRow).where(WorkerRow.seen_at > datetime.now(UTC) - ALIVE_WITHIN).order_by(WorkerRow.seen_at.desc())
    )
    alive = (await session.scalars(query)).all()
    inboxes = {row.state["inbox"] for row in alive}
    return {
        "workers": len(alive),
        # One worker watches the inbox and the others stand by.
        "inbox": next(
            (state for state in ("watching", "not set up", "reconnecting", "standby") if state in inboxes), "off"
        ),
        "models": alive[0].state["models"] if alive else [],
    }


def clock_view(clock: Any) -> Json:
    return {
        "anchor_real": clock.anchor_real,
        "anchor_business": clock.anchor_business,
        "seconds_per_day": clock.seconds_per_day,
        "paused": clock.paused,
    }


async def invoices(session: AsyncSession, *, after: str | None = None, limit: int = 500) -> Json:
    query = select(InvoiceRow).order_by(InvoiceRow.number).limit(limit + 1)
    if after:
        query = query.where(InvoiceRow.number > after)
    rows = (await session.scalars(query)).all()
    page = rows[:limit]
    return {"items": await _with_track(session, page), "next": page[-1].number if len(rows) > limit else None}


async def _with_track(session: AsyncSession, rows: Sequence[InvoiceRow]) -> list[Json]:
    """Adds the emails and replies of the current cycle, for the small timeline on each row."""
    numbers = [row.number for row in rows]
    emails: defaultdict[str, list[Json]] = defaultdict(list)
    sent = await session.execute(
        select(EmailRow.invoice_no, EmailRow.cycle, EmailRow.step, EmailRow.status, EmailRow.business_at)
        .where(EmailRow.invoice_no.in_(numbers))
        .order_by(EmailRow.business_at)
    )
    cycles = {row.number: row.cycle for row in rows}
    for number, cycle, step, status, at in sent:
        if cycle == cycles[number]:
            emails[number].append({"step": step, "status": status, "at": at})
    replies: defaultdict[str, list[Json]] = defaultdict(list)
    said = await session.execute(
        select(StatementRow.invoice_no, StatementRow.kind, ReplyRow.business_at)
        .join(ReplyRow, ReplyRow.id == StatementRow.reply_id)
        .where(StatementRow.invoice_no.in_(numbers))
        .order_by(ReplyRow.business_at)
    )
    for number, kind, at in said:
        replies[number].append({"kind": kind, "at": at})
    return [{**invoice_view(row), "emails": emails[row.number], "replies": replies[row.number]} for row in rows]


def invoice_view(row: InvoiceRow) -> Json:
    return {
        "number": row.number,
        "customer": row.customer.name,
        "customer_slug": row.customer.slug,
        "contact_name": row.customer.contact_name,
        "email": row.customer.email,
        "amount": row.amount,
        "received": row.received,
        "credited": row.credited,
        "balance": row.amount - row.received - row.credited,
        "invoiced_on": row.invoiced_on,
        "due_on": row.due_on,
        "status": row.status,
        "reason": row.reason,
        "status_since": row.status_since,
        "steps_sent": row.steps_sent,
        "cycle": row.cycle,
        "chasing_since": row.chasing_since,
        "next_timer": row.next_timer,
        "next_at": row.next_at,
        "promise": row.promise,
        "claimed_amount": row.claimed_amount,
        "actions": actions_for(Status(row.status)),
        "version": row.version,
    }


async def attention(session: AsyncSession) -> Json:
    rows = (
        await session.scalars(
            select(InvoiceRow).where(InvoiceRow.status.in_(NEEDS_PERSON)).order_by(desc(_BALANCE), InvoiceRow.number)
        )
    ).all()
    replies = await _replies(session, [row.last_reply_id for row in rows if row.last_reply_id])
    strays = await session.scalars(select(ReplyRow).where(ReplyRow.status == "unmatched").order_by(ReplyRow.id))
    return {
        "items": [
            {**invoice_view(row), "last_reply": _said_about(replies, row.last_reply_id, row.number)} for row in rows
        ],
        "strays": [reply_view(row) for row in strays],
    }


async def _replies(session: AsyncSession, ids: Sequence[UUID]) -> dict[UUID, tuple[ReplyRow, list[StatementRow]]]:
    replies = {
        row.id: (row, list[StatementRow]())
        for row in await session.scalars(select(ReplyRow).where(ReplyRow.id.in_(ids)))
    }
    for statement in await session.scalars(select(StatementRow).where(StatementRow.reply_id.in_(ids))):
        replies[statement.reply_id][1].append(statement)
    return replies


def _said_about(
    replies: dict[UUID, tuple[ReplyRow, list[StatementRow]]], reply_id: UUID | None, number: str
) -> Json | None:
    if reply_id is None or reply_id not in replies:
        return None
    reply, statements = replies[reply_id]
    about = next((item for item in statements if item.invoice_no == number), None)
    return {
        **reply_view(reply),
        "statement": statement_view(about) if about else None,
        "corrected": reply.corrected,
        "also_about": sorted(item.invoice_no for item in statements if item.invoice_no != number),
    }


def reply_view(row: ReplyRow) -> Json:
    return {
        "id": row.id,
        "from": row.from_address,
        "subject": row.subject,
        "text": row.text,
        "attachments": row.attachments,
        "at": row.business_at,
        "matched_by": row.matched_by,
        "status": row.status,
    }


def statement_view(row: StatementRow) -> Json:
    return {"kind": row.kind, "topic": row.topic, "summary": row.summary, "quote": row.quote, **row.details}


async def _unread(session: AsyncSession, number: str) -> dict[UUID, datetime | None]:
    """Replies nobody has read yet, and when the agent will try, if the models made it wait."""
    waiting = (JobRow.kind == "read_reply") & (JobRow.status == "waiting") & (JobRow.run_at > func.now())
    rows = await session.execute(
        select(ReplyRow.id, JobRow.run_at)
        .outerjoin(JobRow, waiting & (JobRow.payload["reply_id"].astext == cast(ReplyRow.id, String)))
        .where(ReplyRow.invoice_no == number, ReplyRow.status == "waiting")
    )
    return {row.id: row.run_at for row in rows}


async def invoice_detail(session: AsyncSession, number: str) -> Json | None:
    row = await session.get(InvoiceRow, number)
    if row is None:
        return None
    emails = await session.scalars(select(EmailRow).where(EmailRow.invoice_no == number).order_by(EmailRow.business_at))
    events = await session.scalars(select(EventRow).where(EventRow.invoice_no == number).order_by(EventRow.id))
    log = events.all()
    unread = await _unread(session, number)
    reply_ids = list({event.reply_id for event in log if event.reply_id} | unread.keys())
    replies = await _replies(session, reply_ids)
    attempts: defaultdict[UUID, list[Json]] = defaultdict(list)
    for attempt in await session.scalars(
        select(AttemptRow).where(AttemptRow.reply_id.in_(reply_ids)).order_by(AttemptRow.id)
    ):
        attempts[attempt.reply_id].append(attempt_view(attempt))
    siblings = await session.scalars(
        select(InvoiceRow)
        .where(InvoiceRow.customer_id == row.customer_id, InvoiceRow.number != number)
        .order_by(InvoiceRow.number)
    )
    [with_track] = await _with_track(session, [row])
    return {
        **with_track,
        "emails_sent": [_email_view(email) for email in emails],
        "conversation": [
            {
                **(_said_about(replies, reply_id, number) or {}),
                "attempts": attempts[reply_id],
                "read_again_at": unread.get(reply_id),
            }
            for reply_id in sorted(reply_ids)
        ],
        "events": [event_view(event, row.customer.name) for event in log],
        "other_invoices": [invoice_view(other) for other in siblings],
    }


async def customer_detail(session: AsyncSession, slug: str) -> Json | None:
    customer = await session.scalar(select(CustomerRow).where(CustomerRow.slug == slug))
    if customer is None:
        return None
    rows = (
        await session.scalars(
            select(InvoiceRow).where(InvoiceRow.customer_id == customer.id).order_by(InvoiceRow.number)
        )
    ).all()
    replies = await session.scalars(
        select(ReplyRow).where(ReplyRow.customer_id == customer.id).order_by(ReplyRow.id.desc()).limit(PAGE)
    )
    said = await _replies(session, [reply.id for reply in replies])
    return {
        "name": customer.name,
        "slug": customer.slug,
        "contact_name": customer.contact_name,
        "email": customer.email,
        "stopped": await session.get(SuppressedAddressRow, customer.email) is not None,
        "invoices": await _with_track(session, rows),
        "replies": [
            {
                **reply_view(reply),
                "statements": [{"invoice_no": item.invoice_no, **statement_view(item)} for item in statements],
            }
            for reply, statements in sorted(said.values(), key=lambda pair: pair[0].id, reverse=True)
        ],
    }


def _email_view(row: EmailRow) -> Json:
    return {
        "id": row.id,
        "cycle": row.cycle,
        "step": row.step,
        "step_name": row.step_name,
        "to": row.to_address,
        "subject": row.subject,
        "body": row.body,
        "status": row.status,
        "problem": row.problem,
        "at": row.business_at,
    }


def attempt_view(row: AttemptRow) -> Json:
    return {
        "source": row.source,
        "model": row.model,
        "accepted": row.accepted,
        "checks": row.checks,
        "error": row.error,
        "latency_ms": row.latency_ms,
        "tokens": row.input_tokens + row.output_tokens,
        "cached_tokens": row.cached_tokens,
        "cost_usd": row.cost_usd,
    }


def event_view(row: EventRow, customer: str | None) -> Json:
    return {
        "id": row.id,
        "kind": row.kind,
        "actor": row.actor,
        "title": row.title,
        "reason": row.reason,
        "invoice_no": row.invoice_no,
        "customer": customer,
        "reply_id": row.reply_id,
        "email_id": row.email_id,
        "status_before": row.status_before,
        "status_after": row.status_after,
        "at": row.at,
        "business_at": row.business_at,
    }


async def activity(session: AsyncSession, *, before: int | None, kind: str | None, limit: int = PAGE) -> Json:
    """Newest first. Pages by id, so page 100 is as fast as page 1 and new events never shift the list."""
    query = (
        select(EventRow, CustomerRow.name, ReplyRow.text)
        .outerjoin(CustomerRow, CustomerRow.id == EventRow.customer_id)
        .outerjoin(ReplyRow, ReplyRow.id == EventRow.reply_id)
        .order_by(EventRow.id.desc())
        .limit(limit + 1)
    )
    if before:
        query = query.where(EventRow.id < before)
    if kind:
        query = query.where(EventRow.kind == kind)
    rows = (await session.execute(query)).all()
    page = rows[:limit]
    return {
        "items": [{**event_view(event, customer), "reply_text": said} for event, customer, said in page],
        "next": page[-1][0].id if len(rows) > limit else None,
    }


async def reading_stats(session: AsyncSession) -> Json:
    """How well and how fast the agent reads."""
    percentile = func.percentile_cont
    answered = AttemptRow.source == "model"
    # Skipped without being asked, because the model was at its limit or resting.
    passed_over = AttemptRow.error.is_not(None) & (AttemptRow.input_tokens == 0) & answered
    totals = (
        await session.execute(
            select(
                func.count(func.distinct(AttemptRow.reply_id)),
                func.sum(AttemptRow.cost_usd),
                func.sum(AttemptRow.input_tokens),
                func.sum(AttemptRow.cached_tokens),
                percentile(0.5).within_group(AttemptRow.latency_ms).filter(answered, AttemptRow.latency_ms > 0),
                percentile(0.95).within_group(AttemptRow.latency_ms).filter(answered, AttemptRow.latency_ms > 0),
            )
        )
    ).one()
    by_reader = await session.execute(
        select(
            func.coalesce(AttemptRow.model, AttemptRow.source),
            func.count(),
            func.sum(case((AttemptRow.accepted, 1), else_=0)),
            func.sum(case((passed_over, 1), else_=0)),
        )
        .group_by(func.coalesce(AttemptRow.model, AttemptRow.source))
        .order_by(func.count().desc())
    )
    to_person = await session.scalar(select(func.count()).select_from(ReplyRow).where(ReplyRow.status == "person"))
    waiting = await session.scalar(select(func.count()).select_from(JobRow).where(JobRow.status == "waiting"))
    dead = await session.scalar(select(func.count()).select_from(JobRow).where(JobRow.status == "dead"))
    failed_checks = await session.execute(
        text("""
            select item ->> 'name', count(*) from attempts, jsonb_array_elements(checks) item
            where not (item ->> 'passed')::boolean group by 1 order by 2 desc
        """)
    )
    budgets = await session.scalars(select(ModelBudgetRow).order_by(ModelBudgetRow.model))
    read, cost, tokens, cached, p50, p95 = totals
    return {
        "read": read,
        "to_person": to_person or 0,
        "cost_usd": float(cost or 0),
        "cached_share": float(cached or 0) / float(tokens) if tokens else 0,
        "latency_p50_ms": round(p50) if p50 is not None else None,
        "latency_p95_ms": round(p95) if p95 is not None else None,
        "readers": [
            {"name": name, "asked": tried - int(skipped), "accepted": int(ok), "busy": int(skipped)}
            for name, tried, ok, skipped in by_reader
        ],
        "failed_checks": [{"name": name, "count": count} for name, count in failed_checks],
        "limits": [
            {"model": row.model, "tokens_per_minute": row.tokens_per_minute, "requests_per_day": row.requests_per_day}
            for row in budgets
        ],
        "queue": {"waiting": waiting or 0, "failed": dead or 0},
    }
