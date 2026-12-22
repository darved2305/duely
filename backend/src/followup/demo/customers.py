"""Plays the customers: signs in to their inbox and answers the agent with real emails."""

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import EmailMessage
from email.parser import BytesParser
from email.policy import SMTP, default
from email.utils import format_datetime, make_msgid, parseaddr
from pathlib import Path

import structlog

from followup.config import Settings
from followup.mail.imap import Inbox
from followup.mail.matching import numbers_in
from followup.mail.message import recipients
from followup.mail.smtp import Sender

log = structlog.get_logger()


@dataclass(frozen=True, slots=True)
class Script:
    number: int
    customer: str
    invoices: tuple[str, ...]
    text: str


def load_scripts(path: Path) -> list[Script]:
    """The replies in sample_replies.md, in order."""
    pattern = re.compile(r"^(\d+)\. \*\*(.+?), (INV-.+?)\*\*\n\s+> (.+)$", re.M)
    return [
        Script(int(number), customer, tuple(invoices.split(", ")), text.strip())
        for number, customer, invoices, text in pattern.findall(path.read_text())
    ]


@dataclass(frozen=True, slots=True)
class Received:
    message: EmailMessage
    uid: int
    invoice: str


def emails_from_agent(inbox: Inbox, agent: str, after: int = 0) -> Iterator[Received]:
    for item in inbox.fetch_after(after):
        message = BytesParser(policy=default).parsebytes(item.raw)
        numbers = numbers_in(str(message["Subject"]))
        if parseaddr(str(message["From"]))[1].lower() == agent.lower() and numbers:
            yield Received(message, item.uid, numbers[0])


def answer(original: EmailMessage, text: str, from_address: str) -> EmailMessage:
    """A reply as a mail app writes it, with the original quoted underneath."""
    reply = EmailMessage(policy=SMTP)
    reply["Message-ID"] = make_msgid(domain="customers.example")
    reply["Date"] = format_datetime(datetime.now(UTC))
    reply["From"] = from_address
    reply["To"] = str(original["From"])
    reply["Subject"] = f"Re: {original['Subject']}"
    reply["In-Reply-To"] = str(original["Message-ID"])
    reply["References"] = f"{original['References'] or ''} {original['Message-ID']}".strip()
    body = original.get_body(preferencelist=("plain",))
    quoted = "\n".join(f"> {line}" for line in (str(body.get_content()) if body else "").splitlines())
    reply.set_content(f"{text}\n\nOn {original['Date']}, {original['From']} wrote:\n\n{quoted}\n")
    return reply


async def send_replies(settings: Settings, received: list[Received], text_for: Callable[[Received], list[str]]) -> int:
    sender = Sender(settings.customer_mail, connections=1)
    sent = 0
    try:
        for item in received:
            customer = next((to for to in recipients(item.message) if "+" in to), settings.customer_mail.address)
            for text in text_for(item):
                await sender.send(answer(item.message, text, customer))
                log.info("customer.replied", invoice=item.invoice, text=text[:70])
                sent += 1
    finally:
        await sender.close()
    return sent
