"""A person says what a reply really means, and the invoice moves to where it should have been."""

from datetime import date
from uuid import UUID

from sqlalchemy.dialects.postgresql import insert

from followup.agent.contract import Topic
from followup.db.clock import business_now
from followup.db.invoices import save_decision, to_domain
from followup.db.tables import InvoiceRow, ReplyRow, StatementRow, SuppressedAddressRow
from followup.domain.decide import decide
from followup.domain.invoice import Claim, ClaimKind, NotAllowed, PromisePart, ReadingCorrected
from followup.domain.money import format_inr

from .context import Context
from .lessons import READING, teach


async def correct_reading(
    context: Context,
    reply_id: UUID,
    *,
    invoice_no: str,
    kind: ClaimKind,
    wants_to_stop: bool = False,
    due_on: date | None = None,
    amount: int | None = None,
    lesson: str | None = None,
) -> None:
    async with context.sessions.begin() as session:
        reply = await session.get(ReplyRow, reply_id, with_for_update=True)
        invoice = await session.get(InvoiceRow, invoice_no, with_for_update=True)
        if reply is None or invoice is None or invoice.customer_id != reply.customer_id:
            raise LookupError("That reply is not about this invoice")
        if kind is ClaimKind.PROMISE and due_on is None:
            raise NotAllowed("Choose the date they promised")

        claim = Claim(
            kind=kind,
            summary=_summary(kind, due_on, amount, wants_to_stop=wants_to_stop),
            promise=(PromisePart(due_on, amount),) if due_on and kind is ClaimKind.PROMISE else (),
            wants_to_stop=wants_to_stop,
        )
        now = await business_now(session)
        decision = decide(to_domain(invoice), ReadingCorrected(claim), now, context.rules)
        invoice.last_reply_id = reply.id
        save_decision(session, invoice, decision, now=now, kind="person_acted", actor="person", reply_id=reply.id)

        values: dict[str, object] = {
            "kind": kind,
            "topic": Topic.STOP_EMAILING if wants_to_stop else Topic.ACKNOWLEDGED if kind is ClaimKind.OTHER else None,
            "summary": claim.summary,
            "quote": reply.text,
            "details": {},
        }
        statement = insert(StatementRow).values(reply_id=reply.id, invoice_no=invoice_no, **values)
        await session.execute(statement.on_conflict_do_update(index_elements=["reply_id", "invoice_no"], set_=values))
        reply.corrected = True
        reply.status = "read"
        if wants_to_stop:
            stop = insert(SuppressedAddressRow).values(
                address=invoice.customer.email, reason=f"Reply about {invoice_no}"
            )
            await session.execute(stop.on_conflict_do_nothing())
        if lesson:
            await teach(session, kind=READING, text=lesson, source="A reply you corrected", customer=invoice.customer)


def _summary(kind: ClaimKind, due_on: date | None, amount: int | None, *, wants_to_stop: bool) -> str:
    if wants_to_stop:
        return "Asked us to stop emailing"
    match kind:
        case ClaimKind.PROMISE:
            how_much = format_inr(amount) if amount else "in full"
            return f"Will pay {how_much} by {due_on:%-d %B}"
        case ClaimKind.DISPUTE:
            return "Disputes this invoice"
        case ClaimKind.PAID:
            return "Says it is already paid"
        case ClaimKind.OTHER:
            return "Nothing that changes the chase"
