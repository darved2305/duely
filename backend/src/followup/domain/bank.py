"""Works out who sent a bank payment and which invoices it settles, and says why.

Bank lines are short and messy: names are cut off, abbreviated or missing. So every clue is weighed and shown,
and only a payment whose sender and amount both fit is called certain. A person confirms all of them.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from .money import format_inr, invoices_paid_by, join_words

TDS_RATES = (1, 2, 5, 10)
_CODES = re.compile(r"\b(NEFT|RTGS|IMPS|UPI|CR|DEP|CLG|CHQ|PART|PMT|LTD|PVT|ENT|CO|NET|OF|CN|[A-Z]{4}\w*\d\w*|\d+)\b")
_INTEREST = re.compile(r"\bINT(EREST)?\s+(CREDIT|CR|PAID)\b", re.I)


class Strength(StrEnum):
    CERTAIN = "certain"
    LIKELY = "likely"
    UNKNOWN = "unknown"
    NOT_CUSTOMER = "not_customer"


@dataclass(frozen=True, slots=True)
class BankLine:
    id: str
    received_on: date
    amount: int
    reference: str
    narration: str


@dataclass(frozen=True, slots=True)
class Debtor:
    """A customer as the bank matcher sees them."""

    id: int
    name: str
    #: Open invoices, oldest first.
    balances: dict[str, int]
    #: Invoice -> what the customer says they paid on it.
    claimed: dict[str, int]
    #: Invoice -> parts they promised.
    promised: dict[str, tuple[int, ...]]
    #: Every amount written in their replies, to recognise a credit note they asked for.
    mentioned: frozenset[int]
    #: Payment references they quoted.
    references: frozenset[str]
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Allocation:
    invoice: str
    amount: int
    credit: int = 0
    credit_reason: str | None = None


@dataclass(frozen=True, slots=True)
class Clue:
    supports: bool
    text: str


@dataclass(frozen=True, slots=True)
class Suggestion:
    strength: Strength
    summary: str
    clues: tuple[Clue, ...]
    customer_id: int | None = None
    allocations: tuple[Allocation, ...] = ()


def suggest(line: BankLine, debtors: Sequence[Debtor]) -> Suggestion:
    if _INTEREST.search(line.narration):
        return Suggestion(Strength.NOT_CUSTOMER, "Interest from the bank", (Clue(True, "The bank calls it interest"),))
    found = _by_reference(line, debtors) or _by_name(line, debtors)
    if found is None:
        return _by_amount_alone(line, debtors)
    debtor, clue, sure = found
    allocations, reason, exact = _split(line, debtor)
    clues = (clue, reason) if reason else (clue,)
    strength = Strength.CERTAIN if sure and exact else Strength.LIKELY
    summary = reason.text if reason and reason.supports else clue.text
    return Suggestion(strength, summary, clues, debtor.id, allocations)


def sender_of(narration: str) -> str:
    """The name in a bank line, without the transfer codes around it."""
    return " ".join(re.sub(r"[^A-Z& ]", " ", _CODES.sub(" ", narration.upper())).split())


# Who sent it


def _by_reference(line: BankLine, debtors: Sequence[Debtor]) -> tuple[Debtor, Clue, bool] | None:
    seen = f"{line.reference} {line.narration}".upper()
    for debtor in debtors:
        for reference in debtor.references:
            digits = re.sub(r"\W", "", reference.upper())
            if len(digits) >= 6 and digits in re.sub(r"[^\w ]", "", seen):
                return debtor, Clue(True, f"{debtor.name} gave us this reference, {reference}"), True
    return None


def _by_name(line: BankLine, debtors: Sequence[Debtor]) -> tuple[Debtor, Clue, bool] | None:
    sender = sender_of(line.narration)
    if not sender:
        return None
    for debtor in debtors:
        for alias in debtor.aliases:
            if alias and alias.upper() in line.narration.upper():
                return debtor, Clue(True, f"You taught me that “{alias}” is {debtor.name}"), True
    words = sender.split()
    named = [debtor for debtor in debtors if _starts_alike(words, debtor.name)]
    if len(named) == 1:
        return named[0], Clue(True, f"The bank line names {sender.title()}"), True
    short = [debtor for debtor in debtors if words[0] == "".join(word[0] for word in debtor.name.upper().split())]
    if len(short) == 1 and len(words[0]) >= 3:
        [debtor] = short
        return debtor, Clue(False, f"{words[0]} could be short for {debtor.name}, but the name is not the same"), False
    return None


def _starts_alike(words: list[str], name: str) -> bool:
    """The first word must be the same. Later words may be cut short, as in PACKAG for Packaging."""
    first, *rest = name.upper().split()
    if words[0] != first:
        return False
    if len(words) == 1 or not rest or len(first) >= 5:
        return True
    return rest[0].startswith(words[1]) or words[1].startswith(rest[0][:3])


def _by_amount_alone(line: BankLine, debtors: Sequence[Debtor]) -> Suggestion:
    sender = sender_of(line.narration)
    fits = [(debtor, number) for debtor in debtors for number, owed in debtor.balances.items() if owed == line.amount]
    nobody = Clue(False, f"No customer is called {sender.title()}" if sender else "The bank line has no name")
    if len(fits) != 1:
        amount = Clue(False, f"No open invoice is for exactly {format_inr(line.amount)}")
        return Suggestion(Strength.UNKNOWN, "The sender is not known", (nobody, amount))
    [(debtor, number)] = fits
    amount = Clue(True, f"{number} is the only open invoice for exactly {format_inr(line.amount)}")
    return Suggestion(Strength.LIKELY, amount.text, (amount, nobody), debtor.id, (Allocation(number, line.amount),))


# What it pays


def _split(line: BankLine, debtor: Debtor) -> tuple[tuple[Allocation, ...], Clue | None, bool]:
    """The invoices, the reason, and whether the amount fits exactly. Tried from the strongest reason to the weakest."""
    amount, balances = line.amount, debtor.balances
    if not balances:
        return (), Clue(False, f"{debtor.name} has nothing open"), False

    group = invoices_paid_by(amount, balances)
    if group:
        names = join_words(group)
        text = f"It is exactly {names}" if len(group) == 1 else f"{names} add up to exactly {format_inr(amount)}"
        return tuple(Allocation(number, balances[number]) for number in group), Clue(True, text), True

    for number, owed in balances.items():
        short = owed - amount
        for rate in TDS_RATES:
            if short > 0 and short * 100 == owed * rate:
                clue = Clue(True, f"It is {number} less {rate}% TDS, {format_inr(short)}")
                return (Allocation(number, amount, short, "TDS"),), clue, True
    for number, owed in balances.items():
        short = owed - amount
        if short > 0 and short in debtor.mentioned:
            clue = Clue(True, f"It is {number} less the {format_inr(short)} credit note they asked for")
            return (Allocation(number, amount, short, "Credit note"),), clue, True
    for number, claimed in debtor.claimed.items():
        if claimed == amount and number in balances:
            clue = Clue(True, f"They told us they paid {format_inr(amount)} on {number}")
            return (Allocation(number, amount),), clue, True
    for number, parts in debtor.promised.items():
        if amount in parts and number in balances:
            return (Allocation(number, amount),), Clue(True, f"They promised {format_inr(amount)} on {number}"), True

    larger = [number for number, owed in balances.items() if owed > amount]
    if len(balances) == 1 and larger:
        [number] = larger
        return (
            (Allocation(number, amount),),
            Clue(True, f"{number} is their only open invoice, so it is a part payment"),
            False,
        )
    return (), Clue(False, f"{format_inr(amount)} does not match any of their open invoices"), False
