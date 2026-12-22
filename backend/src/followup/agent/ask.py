"""Understands a question about the receivables. It only works out what is being asked.

The answer is worked out from the database by services/answers.py, so a figure can never be made up.
Questions that are plain enough are recognised without a model.
"""

import re
from collections.abc import Sequence
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .contract import strict_schema
from .groq import ModelAnswerUnusable, ModelUnavailable, Request
from .model import Model


class About(StrEnum):
    WAITING = "waiting_for_a_decision"
    EXPECTED = "money_expected"
    PROMISES = "promised_payments"
    MISSED = "missed_promises"
    DISPUTES = "disputes"
    SAYS_PAID = "says_paid"
    LARGEST = "largest_debts"
    OLDEST = "oldest_debts"
    SILENT = "no_reply"
    STOPPED = "asked_to_stop"
    RECEIVED = "money_received"
    UNMATCHED = "bank_payments_to_match"
    RECENT = "recent_activity"
    CUSTOMER = "one_customer"
    INVOICE = "one_invoice"
    OTHER = "something_else"


class Period(StrEnum):
    TODAY = "today"
    THIS_WEEK = "this_week"
    NEXT_WEEK = "next_week"
    THIS_MONTH = "this_month"
    NEXT_MONTH = "next_month"
    ANY = "any"


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")

    about: About
    customer: str | None = Field(description="The customer's name as written in the question, if there is one")
    invoice: str | None = Field(description="The invoice number, such as INV-104, if there is one")
    period: Period


SYSTEM = """\
You sort questions from Meera, who collects overdue invoices for a company. Work out what she is asking about. \
Do not answer.

waiting_for_a_decision: what she should do or look at first
money_expected: how much will come in, a forecast
promised_payments: who promised to pay, or what is due in a period
missed_promises: who broke a promise or did not pay on the promised day
disputes: complaints, disputed or held invoices
says_paid: who says they have already paid
largest_debts: who owes the most
oldest_debts: what is most overdue
no_reply: who has not answered
asked_to_stop: who does not want emails
money_received: what has been paid
bank_payments_to_match: money in the bank that is not matched
recent_activity: what happened, what the agent did, what changed
one_customer: the position of one named customer
one_invoice: the position of one numbered invoice
something_else: anything else, including requests to change, send or delete something

`period` is `any` unless the question names one.
"""

_PLAIN: tuple[tuple[re.Pattern[str], About, Period], ...] = tuple(
    (re.compile(pattern, re.I), about, period)
    for pattern, about, period in (
        (
            r"^(please )?(mark|delete|remove|close|send|email|cancel|change|update|stop|start|pay|write off)\b",
            About.OTHER,
            Period.ANY,
        ),
        (r"^what (should i|do i need to) (focus on|do|look at)( today| first| next)?\W*$", About.WAITING, Period.ANY),
        (r"^how much (will|can|should) we (collect|get|receive)( this month)?\W*$", About.EXPECTED, Period.THIS_MONTH),
        (r"^(which|what) payments are (promised|due|coming)( in)? next week\W*$", About.PROMISES, Period.NEXT_WEEK),
        (r"^(which|what) payments are (promised|due|coming) this week\W*$", About.PROMISES, Period.THIS_WEEK),
        (r"^who owes( us)? the most\W*$", About.LARGEST, Period.ANY),
        (r"^(which|what) (disputes are open|invoices are disputed)\W*$", About.DISPUTES, Period.ANY),
        (r"^(has anyone|who( has)?) broken? (a|their) promise\W*$", About.MISSED, Period.ANY),
        (r"^what( has|.s)? changed( recently| since yesterday| today)?\W*$", About.RECENT, Period.ANY),
        (r"^who has(n.t| not) (replied|answered)\W*$", About.SILENT, Period.ANY),
        (r"^who (says|said) they (have )?(already )?paid\W*$", About.SAYS_PAID, Period.ANY),
    )
)
_ONE_CUSTOMER = re.compile(
    r"^(?:where does|where is|how is|what about|tell me about) (.+?)(?: stand| doing)?\W*$", re.I
)


async def understand(question: str, models: Sequence[Model]) -> Question | None:
    """None when no model could say. Raises ModelUnavailable when all of them are busy."""
    for pattern, about, period in _PLAIN:
        if pattern.match(question.strip()):
            return Question(about=about, customer=None, invoice=None, period=period)
    if number := re.search(r"\bINV[\s-]*(\d{2,6})\b", question, re.I):
        return Question(about=About.INVOICE, customer=None, invoice=f"INV-{number[1]}", period=Period.ANY)
    if (named := _ONE_CUSTOMER.match(question.strip())) and len(named[1].split()) <= 5:
        return Question(about=About.CUSTOMER, customer=named[1], invoice=None, period=Period.ANY)

    busy: ModelUnavailable | None = None
    for model in models:
        try:
            timed = await model.ask(Request(SYSTEM, question, strict_schema(Question)))
            return Question.model_validate_json(timed.answer.text)
        except ModelUnavailable as error:
            busy = error
        except ModelAnswerUnusable, ValidationError:
            continue
    if busy:
        raise busy
    return None
