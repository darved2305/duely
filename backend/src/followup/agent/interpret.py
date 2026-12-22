"""Turns a checked reading into one claim per invoice. Plain code, because this part has right answers."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date

from followup.domain.invoice import Claim, ClaimKind, PromisePart
from followup.domain.money import format_inr, invoices_paid_by, join_words
from followup.mail.matching import numbers_in

from .contract import Reading, Statement, Topic
from .dates import is_vague
from .prompt import Email

#: When one email says several things about an invoice, the one that needs the most care wins.
_WEIGHT = {ClaimKind.DISPUTE: 3, ClaimKind.PAID: 2, ClaimKind.PROMISE: 1, ClaimKind.OTHER: 0}


@dataclass(frozen=True, slots=True)
class InvoiceClaim:
    invoice: str
    claim: Claim
    statement: Statement


def claims_from(reading: Reading, email: Email) -> list[InvoiceClaim]:
    balances = {invoice.number: invoice.balance for invoice in email.invoices}
    found: dict[str, list[InvoiceClaim]] = {}
    for statement in reading.statements:
        for number, claim in _per_invoice(statement, email, balances):
            found.setdefault(number, []).append(InvoiceClaim(number, claim, statement))
    return [_combine(claims) for _, claims in sorted(found.items())]


def _per_invoice(statement: Statement, email: Email, balances: Mapping[str, int]) -> list[tuple[str, Claim]]:
    numbers = [number for number in dict.fromkeys(statement.invoices) if number in balances]
    if not numbers and email.replying_to in balances:
        numbers = [email.replying_to] if email.replying_to else []
    match statement.kind:
        case ClaimKind.PAID:
            return _paid(statement, numbers, balances, names_invoices=bool(numbers_in(email.text)))
        case ClaimKind.PROMISE:
            return [
                (number, _promise(statement, email, balances[number], shared=len(numbers) > 1)) for number in numbers
            ]
        case ClaimKind.DISPUTE:
            return [(number, Claim(ClaimKind.DISPUTE, statement.summary)) for number in numbers]
        case ClaimKind.OTHER:
            wants_to_stop = statement.topic is Topic.STOP_EMAILING
            return [
                (number, Claim(ClaimKind.OTHER, statement.summary, wants_to_stop=wants_to_stop)) for number in numbers
            ]


def _paid(
    statement: Statement, numbers: list[str], balances: Mapping[str, int], *, names_invoices: bool
) -> list[tuple[str, Claim]]:
    amount = statement.paid_amount
    if amount is None:
        return [(number, Claim(ClaimKind.PAID, statement.summary)) for number in numbers]
    # A lump sum rarely says what it is for. If it is exactly the sum of some open invoices, that is the answer,
    # unless the customer named the invoice or the amount already fits the one they are replying to.
    candidates = numbers if len(numbers) > 1 or names_invoices else list(balances)
    if amount not in {balances[number] for number in numbers}:
        settled = invoices_paid_by(amount, {number: balances[number] for number in candidates})
        if settled:
            summary = f"Says {format_inr(amount)} was paid, which is exactly {join_words(settled)}"
            return [(number, Claim(ClaimKind.PAID, summary)) for number in settled]
    if len(numbers) == 1:
        [number] = numbers
        part = amount if amount < balances[number] else None
        return [(number, Claim(ClaimKind.PAID, statement.summary, paid_amount=part))]
    summary = f"Says {format_inr(amount)} was paid across {join_words(numbers)}, but not how it is split"
    return [(number, Claim(ClaimKind.PAID, summary)) for number in numbers]


def _promise(statement: Statement, email: Email, balance: int, *, shared: bool) -> Claim:
    parts = tuple(
        PromisePart(
            due_on=date.fromisoformat(payment.due_on),
            # An amount shared by several invoices cannot be split, so each keeps "whatever is left".
            amount=None if shared or payment.amount is None or payment.amount >= balance else payment.amount,
            is_estimate=is_vague(payment.due_words, email.received_on),
        )
        for payment in statement.promised
        if payment.due_on
    )
    return Claim(ClaimKind.PROMISE, statement.summary, promise=parts, depends_on=statement.depends_on)


def _combine(claims: list[InvoiceClaim]) -> InvoiceClaim:
    main = max(claims, key=lambda item: _WEIGHT[item.claim.kind])
    claim = main.claim
    promise = next((item.claim.promise for item in claims if item.claim.promise), ())
    if claim.kind is ClaimKind.PAID and promise:
        claim = replace(claim, promise=promise)
    if any(item.claim.wants_to_stop for item in claims):
        claim = replace(claim, wants_to_stop=True)
    others = [item.claim.summary for item in claims if item is not main]
    if others and claim.kind is not ClaimKind.OTHER:
        claim = replace(claim, summary=". ".join([claim.summary, *others]))
    return replace(main, claim=claim)
