"""Bank payments: suggests what each one is for, and records what a person decides."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from followup.agent.checks import amounts_in
from followup.db.clock import business_now
from followup.db.events import add_event
from followup.db.invoices import save_decision, to_domain
from followup.db.tables import AllocationRow, BankPaymentRow, CustomerRow, InvoiceRow, LessonRow, ReplyRow, StatementRow
from followup.domain.bank import Allocation, BankLine, Debtor, Strength, Suggestion, sender_of, suggest
from followup.domain.decide import decide
from followup.domain.invoice import FINISHED, NotAllowed, PaymentReceived, PaymentUndone, Status
from followup.domain.money import format_inr

from .context import Context
from .lessons import NAME, mark_used, teach
from .people import Conflict


@dataclass(frozen=True, slots=True)
class Suggested:
    payment: BankPaymentRow
    suggestion: Suggestion


async def suggestions(session: AsyncSession, payments: Sequence[BankPaymentRow]) -> list[Suggested]:
    debtors = await _debtors(session)
    return [Suggested(payment, suggest(_line(payment), debtors)) for payment in payments]


async def open_payments(session: AsyncSession) -> list[Suggested]:
    query = select(BankPaymentRow).where(BankPaymentRow.status == "open").order_by(BankPaymentRow.id)
    return await suggestions(session, (await session.scalars(query)).all())


async def _debtors(session: AsyncSession) -> list[Debtor]:
    """Everything known about who owes what, in four queries however many payments there are."""
    invoices: defaultdict[int, list[InvoiceRow]] = defaultdict(list)
    customers = {row.id: row for row in await session.scalars(select(CustomerRow).order_by(CustomerRow.id))}
    for invoice in await session.scalars(
        select(InvoiceRow).where(InvoiceRow.status.not_in(FINISHED)).order_by(InvoiceRow.due_on)
    ):
        invoices[invoice.customer_id].append(invoice)
    aliases: defaultdict[int, list[str]] = defaultdict(list)
    for customer_id, alias in await session.execute(
        select(LessonRow.customer_id, LessonRow.alias).where(LessonRow.kind == NAME, LessonRow.alias.is_not(None))
    ):
        if customer_id is not None and alias:
            aliases[customer_id].append(alias)
    mentioned: defaultdict[int, set[int]] = defaultdict(set)
    references: defaultdict[int, set[str]] = defaultdict(set)
    claimed: defaultdict[int, dict[str, int]] = defaultdict(dict)
    said = await session.execute(
        select(ReplyRow.customer_id, ReplyRow.text, StatementRow.invoice_no, StatementRow.details)
        .join(StatementRow, StatementRow.reply_id == ReplyRow.id)
        .where(ReplyRow.customer_id.is_not(None))
    )
    for customer_id, text, number, details in said:
        if customer_id is None:
            continue
        mentioned[customer_id] |= amounts_in(text)
        if reference := details.get("payment_reference"):
            references[customer_id].add(reference)
        if amount := details.get("paid_amount"):
            claimed[customer_id][number] = amount
    return [
        Debtor(
            id=customer.id,
            name=customer.name,
            balances={row.number: row.amount - row.received - row.credited for row in invoices[customer.id]},
            claimed=claimed[customer.id],
            promised={
                row.number: tuple(part["amount"] for part in row.promise if part["amount"])
                for row in invoices[customer.id]
            },
            mentioned=frozenset(mentioned[customer.id]),
            references=frozenset(references[customer.id]),
            aliases=tuple(aliases[customer.id]),
        )
        for customer in customers.values()
    ]


async def match_payment(
    context: Context,
    payment_id: str,
    *,
    customer_slug: str,
    allocations: Sequence[Allocation],
    version: int,
    remember: bool,
) -> None:
    async with context.sessions.begin() as session:
        payment = await _get(session, payment_id, version)
        customer = await session.scalar(select(CustomerRow).where(CustomerRow.slug == customer_slug))
        if customer is None:
            raise LookupError("There is no such customer")
        now = await business_now(session)
        if payment.status == "matched":
            await _take_back(session, context, payment, now)
        await _match(session, context, payment, customer, allocations, now)
        sender = sender_of(payment.narration)
        if remember and sender:
            text = f"“{sender}” on the bank statement is {customer.name}"
            await teach(session, kind=NAME, text=text, source="A payment you matched", customer=customer, alias=sender)


async def match_all_certain(context: Context) -> int:
    """Confirm every payment whose sender and amount both fit. A person starts this, never the agent."""
    async with context.sessions.begin() as session:
        now = await business_now(session)
        matched = 0
        # One at a time, because each match changes what the others can be for.
        while True:
            certain = [item for item in await open_payments(session) if item.suggestion.strength is Strength.CERTAIN]
            if not certain:
                return matched
            [first, *_] = certain
            customer = await session.get_one(CustomerRow, first.suggestion.customer_id)
            await _match(session, context, first.payment, customer, first.suggestion.allocations, now)
            await session.flush()
            matched += 1


async def set_aside(context: Context, payment_id: str, *, status: str, version: int) -> None:
    async with context.sessions.begin() as session:
        payment = await _get(session, payment_id, version)
        now = await business_now(session)
        if payment.status == "matched":
            await _take_back(session, context, payment, now)
        payment.status = status
        payment.customer_id = None
        titles = {
            "open": "Payment opened again",
            "not_customer": "Not from a customer",
            "unidentified": "Sender not known yet",
        }
        reason = f"{format_inr(payment.amount)} on {payment.received_on:%-d %B}, {payment.narration}"
        add_event(session, kind="person_acted", actor="person", title=titles[status], reason=reason, now=now)


async def _match(
    session: AsyncSession, context: Context, payment: BankPaymentRow, customer: CustomerRow,
    allocations: Sequence[Allocation], now: datetime,
) -> None:  # fmt: skip
    placed = sum(item.amount for item in allocations)
    if placed > payment.amount:
        raise NotAllowed(f"The split is {format_inr(placed - payment.amount)} more than the payment")
    for item in sorted(allocations, key=lambda item: item.invoice):
        row = await session.get(InvoiceRow, item.invoice, with_for_update=True)
        if row is None or row.customer_id != customer.id:
            raise NotAllowed(f"{item.invoice} does not belong to {customer.name}")
        note = f"Bank payment of {payment.received_on:%-d %B}" + (
            f", ref {payment.reference}" if payment.reference else ""
        )
        if item.credit and item.credit_reason:
            note = f"{item.credit_reason}. {note}"
        decision = decide(to_domain(row), PaymentReceived(item.amount, item.credit, note), now, context.rules)
        save_decision(session, row, decision, now=now, kind="person_acted", actor="person")
        session.add(
            AllocationRow(
                payment_id=payment.id, invoice_no=row.number, amount=item.amount, credit=item.credit,
                credit_reason=item.credit_reason,
            )
        )  # fmt: skip
    payment.status = "matched"
    payment.customer_id = customer.id
    if advance := payment.amount - placed:
        add_event(
            session, kind="person_acted", actor="person", title="Advance kept", now=now, customer_id=customer.id,
            reason=f"{format_inr(advance)} from {customer.name} is not for any open invoice yet",
        )  # fmt: skip
    used = await session.scalars(select(LessonRow).where(LessonRow.kind == NAME, LessonRow.customer_id == customer.id))
    await mark_used(
        session, [item.id for item in used if item.alias and item.alias.upper() in payment.narration.upper()]
    )


async def _take_back(session: AsyncSession, context: Context, payment: BankPaymentRow, now: datetime) -> None:
    rows = await session.scalars(select(AllocationRow).where(AllocationRow.payment_id == payment.id))
    for item in rows.all():
        invoice = await session.get_one(InvoiceRow, item.invoice_no, with_for_update=True)
        if invoice.status == Status.CLOSED:
            raise NotAllowed(f"{invoice.number} has been closed since, so this match can no longer change")
        decision = decide(to_domain(invoice), PaymentUndone(item.amount, item.credit), now, context.rules)
        save_decision(session, invoice, decision, now=now, kind="person_acted", actor="person")
    await session.execute(delete(AllocationRow).where(AllocationRow.payment_id == payment.id))


async def _get(session: AsyncSession, payment_id: str, version: int) -> BankPaymentRow:
    payment = await session.get(BankPaymentRow, payment_id, with_for_update=True)
    if payment is None:
        raise LookupError("There is no such payment")
    if payment.version != version:
        raise Conflict("This payment changed while you were looking at it. Check it again")
    return payment


def _line(row: BankPaymentRow) -> BankLine:
    return BankLine(row.id, row.received_on, row.amount, row.reference, row.narration)
