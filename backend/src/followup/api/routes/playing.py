"""Lets someone answer as the customer from the page, in a demo.

It sends a real email from the test customers' inbox, and the agent finds it like any other. It only exists
while the app uses its own mail server, so it can never be used with real customers.
"""

from datetime import UTC, datetime
from email.utils import format_datetime

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from followup.api.dependencies import ContextOf
from followup.api.requests import PlayCustomer
from followup.config import Settings
from followup.db.tables import EmailRow
from followup.demo.customers import answer
from followup.domain.invoice import NotAllowed
from followup.mail.message import Outgoing, build
from followup.mail.smtp import MailRejected, MailUnavailable, Sender

router = APIRouter(prefix="/api", tags=["demo"])


def can_play(settings: Settings) -> bool:
    return settings.customer_mail.ready and not settings.customer_mail.tls


@router.post("/invoices/{number}/play-customer", status_code=202)
async def play_customer(context: ContextOf, number: str, request: PlayCustomer) -> None:
    settings = context.settings
    if not can_play(settings):
        raise HTTPException(404, "This only works with the built-in mail server")
    async with context.sessions() as session:
        query = select(EmailRow).where(EmailRow.invoice_no == number, EmailRow.status == "sent")
        sent = await session.scalar(query.order_by(EmailRow.sent_at.desc()).limit(1))
    if sent is None:
        raise NotAllowed("The agent has not emailed this customer yet, so there is nothing to answer")
    original = build(
        Outgoing(
            message_id=sent.message_id, from_name=settings.sender_name, from_address=settings.agent_mail.address,
            to_name="", to_address=sent.to_address, subject=sent.subject, body=sent.body,
        ),
        sent.sent_at or datetime.now(UTC),
    )  # fmt: skip
    reply = answer(original, request.text, sent.to_address)
    reply.replace_header("Date", format_datetime(datetime.now(UTC)))
    sender = Sender(settings.customer_mail, connections=1)
    try:
        await sender.send(reply)
    except (MailRejected, MailUnavailable) as error:
        raise HTTPException(503, "The mail server is not answering. Try again in a moment") from error
    finally:
        await sender.close()
