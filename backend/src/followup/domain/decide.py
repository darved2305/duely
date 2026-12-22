"""Every rule the agent follows, in one pure function.

`decide(invoice, happening, now, rules)` returns the invoice's next state and the reason for it. It reads
no clock, opens no connection and calls no model, so every rule can be tested in microseconds and
replayed exactly. The language model never gets near this file: it only fills in a `Claim`.
"""

from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from .clock import end_of
from .invoice import (
    AddressBlocked,
    Claim,
    ClaimKind,
    CloseInvoice,
    CouldNotRead,
    CustomerReplied,
    Decision,
    DisputeResolved,
    Happening,
    Invoice,
    NotAllowed,
    PaymentNotReceived,
    PaymentReceived,
    PaymentUndone,
    PersonMarkedDisputed,
    PersonRecordedPromise,
    PromisePart,
    ReadingCorrected,
    ResumeChasing,
    StartChasing,
    Status,
    StopChasing,
    Timer,
    TimerFired,
)
from .money import format_inr
from .playbook import Playbook

LATE_AFTER = timedelta(hours=12)


@dataclass(frozen=True, slots=True)
class Rules:
    playbook: Playbook
    #: How long after the last step to wait for an answer before calling it silence.
    reply_window: timedelta = timedelta(days=3)


def decide(invoice: Invoice, happening: Happening, now: datetime, rules: Rules) -> Decision:
    match happening:
        case StartChasing(at):
            return _start(invoice, max(at or now, now))
        case TimerFired():
            return _timer(invoice, now, rules)
        case CustomerReplied(claim):
            return _reply(invoice, claim)
        case CouldNotRead(reason):
            return _hand_over(invoice, Status.UNSURE, "Needs a person", reason, keep_promise=True)
        case AddressBlocked(reason):
            return _hand_over(invoice, Status.OPTED_OUT, "Emails stopped", reason)
        case PaymentReceived():
            return _payment_received(invoice, happening)
        case PaymentNotReceived(note):
            _require(
                invoice, {Status.CONFIRMING}, "Only a payment the customer says they made can be marked not received"
            )
            return _chase_again(
                invoice, now, "Payment not received", note or "The payment is not in the bank, so chasing starts again"
            )
        case PaymentUndone():
            return _payment_undone(invoice, happening)
        case ReadingCorrected(claim):
            return _corrected(invoice, claim, now)
        case StopChasing(note):
            _require(invoice, {Status.CHASING, Status.PROMISED}, "The agent is not chasing this invoice")
            return _hand_over(
                invoice, Status.UNSURE, "Chasing stopped", note or "Stopped by a person", keep_promise=True
            )
        case DisputeResolved(credit, note):
            return _dispute_resolved(invoice, credit, note, now)
        case ResumeChasing(note):
            if not invoice.needs_person:
                raise NotAllowed("Chasing can only resume on an invoice that is waiting for a person")
            return _chase_again(invoice, now, "Chasing resumed", note or "Resumed by a person")
        case CloseInvoice(note):
            if invoice.finished:
                raise NotAllowed("This invoice is already finished")
            return Decision(_settle(invoice, Status.CLOSED), "Invoice closed", note or "Closed by a person")
        case PersonRecordedPromise(due_on, amount, note):
            _require_open(invoice)
            _require_amount(invoice, amount)
            return _promised(invoice, (PromisePart(due_on, amount),), note or "Recorded by a person")
        case PersonMarkedDisputed(note):
            _require_open(invoice)
            return _hand_over(invoice, Status.DISPUTED, "Marked as disputed", note or "Marked by a person")


# Chasing


def _start(invoice: Invoice, now: datetime) -> Decision:
    _require(invoice, {Status.NOT_STARTED}, "Chasing has already started on this invoice")
    return Decision(_new_cycle(invoice, now), "Chasing started", "The invoice is overdue")


def _new_cycle(invoice: Invoice, now: datetime) -> Invoice:
    """Day 0 is now. A restart begins at the reminder, because the later emails say nobody has replied."""
    return replace(
        invoice,
        status=Status.CHASING,
        cycle=invoice.cycle + 1,
        steps_sent=0,
        chasing_since=now,
        next_timer=Timer.SEND_STEP,
        next_at=now,
        promise=(),
        vague_replies=0,
        claimed_amount=None,
    )


def _timer(invoice: Invoice, now: datetime, rules: Rules) -> Decision:
    match invoice.next_timer:
        case Timer.SEND_STEP:
            return _send_step(invoice, now, rules)
        case Timer.FLAG_SILENCE:
            return _silence(invoice, rules)
        case Timer.CHECK_PROMISE:
            return _promise_passed(invoice, now)
        case None:
            raise NotAllowed("Nothing is scheduled for this invoice")


def _send_step(invoice: Invoice, now: datetime, rules: Rules) -> Decision:
    if invoice.steps_sent >= rules.playbook.length:
        # Someone removed the remaining steps while this invoice was being chased.
        return _silence(invoice, rules)
    step = rules.playbook.step(invoice.steps_sent + 1)
    sent = replace(invoice, steps_sent=step.number)
    if step.number < rules.playbook.length:
        gap = timedelta(days=rules.playbook.step(step.number + 1).day - step.day)
        sent = replace(sent, next_timer=Timer.SEND_STEP, next_at=_sent_at(invoice, now) + gap)
    else:
        sent = replace(sent, next_timer=Timer.FLAG_SILENCE, next_at=_sent_at(invoice, now) + rules.reply_window)
    return Decision(sent, f"{step.name} due", f"Day {step.day} of the playbook", send_step=step.number)


def _sent_at(invoice: Invoice, now: datetime) -> datetime:
    """The planned time, so days 3 and 7 stay exact. If the agent was down and is running late, the real
    time, so the customer still gets the full gap and never two emails at once."""
    planned = invoice.next_at or now
    return planned if now - planned < LATE_AFTER else now


def _silence(invoice: Invoice, rules: Rules) -> Decision:
    emails = f"All {rules.playbook.length} emails were sent"
    if invoice.vague_replies:
        reason = f"{emails}. The customer replied, but never said when they will pay"
        return _hand_over(invoice, Status.NO_REPLY, "No clear answer", reason)
    return _hand_over(invoice, Status.NO_REPLY, "No reply", f"{emails} and the customer has not replied")


def _promise_passed(invoice: Invoice, now: datetime) -> Decision:
    due = [part for part in invoice.promise if end_of(part.due_on) <= now]
    part = due[0] if due else invoice.promise[0]
    amount = _part_amount(invoice, part)
    reason = f"{format_inr(amount)} was promised by {_day(part.due_on)} and no payment has been recorded"
    return _hand_over(invoice, Status.PROMISE_MISSED, "Promise date passed", reason, keep_promise=True)


# Replies


def _reply(invoice: Invoice, claim: Claim) -> Decision:
    if invoice.finished:
        return Decision(invoice, "Reply logged", f"{claim.summary}. The invoice is already {invoice.status}")
    if claim.wants_to_stop:
        return _hand_over(
            invoice, Status.OPTED_OUT, "Asked us to stop", f"{claim.summary}. No more emails go to this address"
        )
    match claim.kind:
        case ClaimKind.DISPUTE:
            return _hand_over(invoice, Status.DISPUTED, "Dispute recorded", claim.summary)
        case ClaimKind.PAID:
            return _says_paid(invoice, claim)
        case ClaimKind.PROMISE:
            return _promises(invoice, claim)
        case ClaimKind.OTHER:
            return _anything_else(invoice, claim)


def _says_paid(invoice: Invoice, claim: Claim) -> Decision:
    waiting = replace(
        _paused(invoice, Status.CONFIRMING),
        promise=claim.promise,
        claimed_amount=min(claim.paid_amount or invoice.balance, invoice.balance),
    )
    return Decision(waiting, "Says paid", f"{claim.summary}. Someone needs to check the bank")


def _promises(invoice: Invoice, claim: Claim) -> Decision:
    if not claim.promise:
        return _anything_else(invoice, claim)
    if invoice.status in {Status.DISPUTED, Status.CONFIRMING, Status.OPTED_OUT}:
        # A person already has this one. New words from the customer never take it off their desk.
        return Decision(
            replace(invoice, promise=claim.promise), "Promise noted", f"{claim.summary}. Still waiting for a person"
        )
    return _promised(invoice, claim.promise, claim.summary)


def _promised(invoice: Invoice, promise: tuple[PromisePart, ...], reason: str) -> Decision:
    parts = tuple(sorted(promise, key=lambda part: part.due_on))
    promised = replace(
        invoice,
        status=Status.PROMISED,
        promise=parts,
        claimed_amount=None,
        next_timer=Timer.CHECK_PROMISE,
        next_at=end_of(parts[0].due_on),
    )
    return Decision(promised, "Promise recorded", reason)


def _anything_else(invoice: Invoice, claim: Claim) -> Decision:
    """Log it and continue the playbook. The timer is left exactly as it was."""
    if invoice.status is not Status.CHASING:
        return Decision(invoice, "Reply logged", claim.summary)
    logged = replace(invoice, vague_replies=invoice.vague_replies + 1)
    return Decision(logged, "Reply logged", f"{claim.summary}. The playbook continues")


# People


def _payment_received(invoice: Invoice, payment: PaymentReceived) -> Decision:
    _require_open(invoice)
    if payment.amount < 0 or payment.credit < 0 or payment.amount + payment.credit == 0:
        raise NotAllowed("Enter the amount that was received")
    if payment.amount + payment.credit > invoice.balance:
        raise NotAllowed(f"That is more than the {format_inr(invoice.balance)} still owed")

    paid = replace(invoice, received=invoice.received + payment.amount, credited=invoice.credited + payment.credit)
    credit = f" and {format_inr(payment.credit)} written off" if payment.credit else ""
    note = f". {payment.note}" if payment.note else ""
    settled = f"{format_inr(payment.amount)} received{credit}"
    if paid.balance == 0:
        return Decision(_settle(paid, Status.PAID), "Paid in full", f"{settled}{note}")

    left = f"{settled}, {format_inr(paid.balance)} still owed{note}"
    rest = _promise_after_payment(invoice, payment.amount)
    if rest:
        return replace(_promised(paid, rest, left), title="Part payment received")
    if invoice.status in {Status.NOT_STARTED, Status.CHASING}:
        # Nothing the customer said is waiting for an answer, so the rest is chased as before.
        return Decision(paid, "Part payment received", left)
    # With no promise for the rest, a person decides what happens next.
    return _hand_over(paid, Status.UNSURE, "Part payment received", f"{left}. No date was given for the rest")


def _payment_undone(invoice: Invoice, payment: PaymentUndone) -> Decision:
    if payment.amount > invoice.received or payment.credit > invoice.credited:
        raise NotAllowed("That payment is not recorded on this invoice")
    before = replace(invoice, received=invoice.received - payment.amount, credited=invoice.credited - payment.credit)
    reason = f"{format_inr(payment.amount)} was matched by mistake, {format_inr(before.balance)} is owed again"
    if invoice.status in {Status.NOT_STARTED, Status.CHASING, Status.PROMISED}:
        return Decision(before, "Payment match undone", reason)
    return Decision(_paused(before, Status.UNSURE), "Payment match undone", reason)


def _corrected(invoice: Invoice, claim: Claim, now: datetime) -> Decision:
    """Put the invoice where the right reading would have put it."""
    _require_open(invoice)
    if claim.wants_to_stop or claim.kind is ClaimKind.DISPUTE or claim.kind is ClaimKind.PAID:
        return _reply(invoice, claim)
    if claim.kind is ClaimKind.PROMISE and claim.promise:
        return _promised(invoice, claim.promise, claim.summary)
    if invoice.status is Status.CHASING:
        return _anything_else(invoice, claim)
    return _chase_again(invoice, now, "Reading corrected", f"{claim.summary}. Chasing starts again")


def _promise_after_payment(invoice: Invoice, received: int) -> tuple[PromisePart, ...]:
    """Drop the promised parts this payment covers. A claimed payment was never part of the promise."""
    if invoice.status is Status.CONFIRMING:
        return invoice.promise
    parts = list(invoice.promise)
    while parts and received > 0:
        amount = parts[0].amount
        if amount is None:
            break
        if received < amount:
            parts[0] = replace(parts[0], amount=amount - received)
            break
        received -= amount
        parts.pop(0)
    return tuple(parts)


def _dispute_resolved(invoice: Invoice, credit: int, note: str, now: datetime) -> Decision:
    _require(invoice, {Status.DISPUTED}, "This invoice is not disputed")
    if not 0 <= credit <= invoice.balance:
        raise NotAllowed(f"The credit must be between ₹0 and {format_inr(invoice.balance)}")
    credited = replace(invoice, credited=invoice.credited + credit)
    if credited.balance == 0:
        return Decision(_settle(credited, Status.CLOSED), "Dispute resolved", note or "The full amount was credited")
    reason = (
        f"{format_inr(credit)} credited, {format_inr(credited.balance)} still owed"
        if credit
        else "Resolved by a person"
    )
    return _chase_again(credited, now, "Dispute resolved", f"{reason}. {note}" if note else reason)


def _chase_again(invoice: Invoice, now: datetime, title: str, reason: str) -> Decision:
    return Decision(_new_cycle(invoice, now), title, reason)


# Shared pieces


def _paused(invoice: Invoice, status: Status) -> Invoice:
    return replace(invoice, status=status, next_timer=None, next_at=None)


def _settle(invoice: Invoice, status: Status) -> Invoice:
    return replace(_paused(invoice, status), promise=(), claimed_amount=None)


def _hand_over(invoice: Invoice, status: Status, title: str, reason: str, *, keep_promise: bool = False) -> Decision:
    if invoice.finished:
        return Decision(invoice, "Reply logged", f"{reason}. The invoice is already {invoice.status}")
    waiting = replace(_paused(invoice, status), promise=invoice.promise if keep_promise else (), claimed_amount=None)
    return Decision(waiting, title, reason)


def _part_amount(invoice: Invoice, part: PromisePart) -> int:
    if part.amount is not None:
        return min(part.amount, invoice.balance)
    return max(invoice.balance - sum(other.amount or 0 for other in invoice.promise), 0)


def _day(day: date) -> str:
    return f"{day.day} {day:%B}"


def _require(invoice: Invoice, allowed: set[Status], message: str) -> None:
    if invoice.status not in allowed:
        raise NotAllowed(message)


def _require_open(invoice: Invoice) -> None:
    if invoice.finished:
        raise NotAllowed("This invoice is already finished")


def _require_amount(invoice: Invoice, amount: int | None) -> None:
    if amount is not None and not 0 < amount <= invoice.balance:
        raise NotAllowed(f"The amount must be between ₹1 and {format_inr(invoice.balance)}")
