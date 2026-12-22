"""Checks a reading against the email it came from. A reading that fails is not used.

Models are poor judges of their own certainty, so nobody asks the model how sure it is. Each check compares
its answer with something that can be verified: the words, the numbers, the calendar and the invoice list.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import pairwise

from followup.domain.invoice import ClaimKind
from followup.domain.money import regroup

from .contract import PromisedPayment, Reading, Topic
from .dates import exact_dates_in, meaning_of, spans_in
from .prompt import Email

FURTHEST_PROMISE = timedelta(days=365)

_STOP_WORDS = re.compile(
    r"\b(unsubscribe|stop (emailing|mailing|sending|contacting)|remove (me|us) from|who is this"
    r"|(do not|don['’]?t) (e-?mail|mail|write to|contact) (me|us))\b",
    re.I,
)
_PAID_WORDS = re.compile(
    r"\b(utr|already paid|payment (is |has been |was )?(done|made|processed|released|settled))\b", re.I
)
_WILL_PAY_WORDS = re.compile(
    r"\b(will|shall|going to|planned|scheduled|expect(ing|ed)?|kar denge|ho jayega)\b.{0,60}"
    r"|\b(balance|remaining|rest)\b.{0,40}\b(by|on|in)\b",
    re.I | re.S,
)
_PROBLEM_WORDS = re.compile(
    r"\b(missing|damaged|broken|defective|short(age| supply| shipment)"
    r"|wrong(?! (e-?mail|person|id|address|number))|incorrect|overcharged|not (as )?ordered"
    r"|never (received|delivered)|does not match|credit note)\b",
    re.I,
)
_SAME_TIME = re.compile(r"\b(along with|together with|same (time|date) as|with the other)\b", re.I)


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    passed: bool
    detail: str


def tidy(reading: Reading, email: Email) -> Reading:
    """Do in code what code does better: work out dates wherever the words have one clear meaning, and write
    amounts the Indian way."""
    settled = reading.model_copy(deep=True)
    for item in settled.statements:
        item.summary = regroup(item.summary).rstrip(". ")
        for payment in item.promised:
            if meant := meaning_of(payment.due_words, email.received_on):
                payment.due_on = meant.isoformat()
    return settled


def check(reading: Reading, email: Email) -> list[Check]:
    return [
        _has_answer(reading),
        _invoices(reading, email),
        _quotes(reading, email),
        _amounts(reading, email),
        _dates(reading, email),
        _signals(reading, email),
    ]


def _result(name: str, problems: list[str], good: str) -> Check:
    return Check(name, not problems, "; ".join(problems) or good)


def _has_answer(reading: Reading) -> Check:
    problems = [] if reading.statements else ["No statement was returned"]
    problems += [
        f"“{item.summary}” is a promise with no payment in `promised`"
        for item in reading.statements
        if item.kind is ClaimKind.PROMISE and not item.promised
    ]
    return _result("Complete", problems, "Every statement has what it needs")


def _invoices(reading: Reading, email: Email) -> Check:
    problems = []
    for item in reading.statements:
        unknown = sorted(set(item.invoices) - email.numbers)
        if unknown:
            problems.append(f"{', '.join(unknown)} is not an open invoice for this customer")
        if not item.invoices and item.kind is not ClaimKind.OTHER:
            problems.append(f"“{item.summary}” names no invoice")
    # An invoice may be mentioned in passing ("a duplicate of INV-109"), so it only counts as missed when no
    # statement quotes the words around it.
    covered = {number for item in reading.statements for number in item.invoices}
    quoted = " ".join(item.quote for item in reading.statements)
    missed = [
        number
        for number in sorted(email.numbers - covered)
        if _names(email.text, number) and not _names(quoted, number)
    ]
    if missed:
        problems.append(f"{', '.join(missed)} is named in the email but not in the reading")
    return _result("Right invoices", problems, "Every invoice belongs to this customer")


def _names(text: str, number: str) -> bool:
    return bool(re.search(rf"\b{re.escape(number)}\b", text, re.I))


def _squash(text: str) -> str:
    straight = text.translate(str.maketrans("“”‘’–—\u00a0", "\"\"''-- "))
    return " ".join(straight.lower().split()).strip(" .\"'")


def _quotes(reading: Reading, email: Email) -> Check:
    source = _squash(email.text)
    problems = [
        f"The quote “{item.quote}” is not in the email"
        for item in reading.statements
        if not _squash(item.quote) or _squash(item.quote) not in source
    ]
    return _result("Quoted from the email", problems, "Every quote is in the email word for word")


def amounts_in(text: str) -> set[int]:
    """Every rupee amount a text could contain: 2,00,000, 1.5 lakh, 50k, 2 crore."""
    scale = {
        "k": 1_000,
        "thousand": 1_000,
        "lakh": 100_000,
        "lac": 100_000,
        "l": 100_000,
        "crore": 10_000_000,
        "cr": 10_000_000,
    }
    found = set()
    for match in re.finditer(r"(\d[\d,]*(?:\.\d+)?)\s*(k|thousand|lakhs?|lacs?|l|crores?|cr)?\b", text.lower()):
        number = float(match[1].replace(",", "").rstrip(".") or 0)
        unit = (match[2] or "").rstrip("s")
        found.add(round(number * scale.get(unit, 1)))
    return found


def _amounts(reading: Reading, email: Email) -> Check:
    stated = amounts_in(email.text)
    claimed = [item.paid_amount for item in reading.statements]
    claimed += [payment.amount for item in reading.statements for payment in item.promised]
    balances = {invoice.balance for invoice in email.invoices}
    problems = [
        f"{amount} is not an amount in the email"
        for amount in claimed
        if amount is not None and amount not in stated and amount not in balances
    ]
    return _result("Right amounts", problems, "Every amount is in the email")


def _dates(reading: Reading, email: Email) -> Check:
    promised_elsewhere = _promised_elsewhere(email)
    problems = [
        problem
        for item in reading.statements
        for payment in item.promised
        for problem in _date_problems(payment, email, promised_elsewhere)
    ]
    promised = {payment.due_on for item in reading.statements for payment in item.promised}
    if promised:
        written = exact_dates_in(email.text, email.received_on)
        problems += [
            f"{day.day} {day:%B} is in the email but not in the reading"
            for day in sorted(written)
            if day >= email.received_on and day.isoformat() not in promised
        ]
    return _result("Right dates", problems, "Every date matches the words in the email")


def _date_problems(payment: PromisedPayment, email: Email, promised_elsewhere: set[date]) -> Iterator[str]:
    if payment.due_on is None:
        yield "A promised payment has no date. Without a date it is `other` with topic will_pay_no_date"
        return
    try:
        due_on = date.fromisoformat(payment.due_on)
    except ValueError:
        yield f"{payment.due_on} is not a date"
        return
    if due_on in promised_elsewhere:
        return
    if due_on < email.received_on - timedelta(days=60) or due_on > email.received_on + FURTHEST_PROMISE:
        yield f"{payment.due_on} is too far from the day the email arrived"
        return
    if _squash(payment.due_words) not in _squash(email.text):
        yield f"The date words “{payment.due_words}” are not in the email"
        return
    spans = spans_in(payment.due_words, email.received_on)
    if not spans and not re.search(r"\d", payment.due_words):
        yield f"“{payment.due_words}” does not say which day"
    if spans and not any(span.first <= due_on <= span.last for span in spans):
        first, last, _ = spans[0]
        meant = first.isoformat() if first == last else f"between {first} and {last}"
        yield f"“{payment.due_words}” means {meant}, not {payment.due_on}"


def _signals(reading: Reading, email: Email) -> Check:
    """Words too important to miss. Each miss would chase someone who paid, complained, promised or asked us to
    stop, so the email is read again by another model. A false alarm only costs one more reading."""
    kinds = {item.kind for item in reading.statements}
    topics = {item.topic for item in reading.statements}
    settled = kinds & {ClaimKind.PAID, ClaimKind.DISPUTE}
    problems = []
    if _STOP_WORDS.search(email.text) and Topic.STOP_EMAILING not in topics:
        problems.append("The email seems to ask us to stop, and the reading does not say so")
    if _PAID_WORDS.search(email.text) and not settled:
        problems.append("The email seems to say a payment was made, and the reading does not say so")
    if _PROBLEM_WORDS.search(email.text) and ClaimKind.DISPUTE not in kinds and Topic.STOP_EMAILING not in topics:
        problems.append("The email seems to complain about something, and the reading has no dispute")
    if ClaimKind.PROMISE not in kinds and ClaimKind.DISPUTE not in kinds and Topic.WANTS_MORE_TIME not in topics:
        if _gives_a_payment_date(email):
            problems.append("The email seems to say when they will pay, and the reading has no promise")
        elif kinds == {ClaimKind.OTHER} and _SAME_TIME.search(email.text) and _promised_elsewhere(email):
            problems.append("The email seems to point to a date already promised for another invoice")
    return _result("Nothing important missed", problems, "No sign of a missed payment or request to stop")


def _promised_elsewhere(email: Email) -> set[date]:
    return {day for invoice in email.invoices for day in invoice.promised_on}


def _gives_a_payment_date(email: Email) -> bool:
    """A future date in the same sentence as words about paying later."""
    sentences = re.split(r"(?<=[.!?])\s+", email.text)
    # "We will pay once our buyer pays us. Expecting that in January." is one thought in two sentences.
    pairs = [*sentences, *(" ".join(pair) for pair in pairwise(sentences))]
    return any(
        _WILL_PAY_WORDS.search(part)
        and re.search(
            r"\b(pay\w*|clear\w*|settle\w*|release\w*|transfer\w*|balance|remaining|rest|cheque|process\w*)\b",
            part,
            re.I,
        )
        and any(span.last > email.received_on for span in spans_in(part, email.received_on))
        for part in pairs
    )
