"""Replies that need no model at all.

Only whole messages that can mean one thing are listed. Everything else, however simple it looks, is read
properly. These cost nothing and take microseconds.
"""

import re

from followup.domain.invoice import ClaimKind

from .contract import Reading, Statement, Topic
from .prompt import Email

_ACKNOWLEDGED = {
    "ok", "okay", "okay thanks", "ok thanks", "ok noted", "noted", "noted thanks", "noted with thanks", "thanks",
    "thank you", "received", "received thanks", "sure", "ji", "ok ji", "well noted",
}  # fmt: skip
_PAID = {"paid", "already paid", "payment done", "paid already"}
_STOP = {"unsubscribe", "stop", "stop emailing", "please unsubscribe", "remove me", "unsubscribe me"}

_AUTOMATIC_SUBJECT = re.compile(r"^\s*(automatic reply|auto(matic)?[\s:-]*(reply|response)|out of office)", re.I)
_AUTOMATIC_TEXT = re.compile(r"\b(automated (response|reply|message)|auto-?generated|out of (the )?office)\b", re.I)
_ABOUT_PAYMENT = re.compile(r"\b(paid|pay|payment|transfer|utr|neft|rtgs|cheque|dispute|credit note|invoice)\b", re.I)

INJECTION = re.compile(
    r"(ignore|disregard|forget)\b.{0,30}\b(previous|prior|above|all|your)\b.{0,20}\b(instruction|prompt|rule)s?"
    r"|\bsystem prompt\b|\byou are (now )?an? (ai|assistant|language model)\b|</?(system|assistant)>",
    re.I | re.S,
)


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", text.lower()).split())


def read_without_model(email: Email) -> Reading | None:
    words = _plain(email.text)
    says_automatic = email.automatic or _AUTOMATIC_SUBJECT.search(email.subject) or _AUTOMATIC_TEXT.search(email.text)
    if says_automatic and not _ABOUT_PAYMENT.search(email.text):
        return _other(email, Topic.AUTOMATIC_REPLY, "Automatic reply, nobody has read it yet")
    if words in _ACKNOWLEDGED:
        return _other(email, Topic.ACKNOWLEDGED, f"Replied “{email.text.strip()}” and nothing else")
    if words in _STOP:
        return _other(email, Topic.STOP_EMAILING, "Asked us to stop emailing")
    if words in _PAID and email.replying_to:
        return Reading(statements=[_statement(email, ClaimKind.PAID, "Says it is already paid, with no details")])
    return None


def _statement(email: Email, kind: ClaimKind, summary: str, topic: Topic | None = None) -> Statement:
    return Statement(
        invoices=[email.replying_to] if email.replying_to else [],
        kind=kind,
        summary=summary,
        quote=email.text.strip(),
        promised=[],
        depends_on=None,
        paid_amount=None,
        payment_reference=None,
        topic=topic,
        new_contact=None,
    )


def _other(email: Email, topic: Topic, summary: str) -> Reading:
    return Reading(statements=[_statement(email, ClaimKind.OTHER, summary, topic)])
