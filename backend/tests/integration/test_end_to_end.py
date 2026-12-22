"""The whole agent, running: a real worker, real SMTP and IMAP, real Postgres and a fast clock.

All 43 invoices are chased, the customers answer with the 41 sample replies, and every invoice must end up where
the rules say it should.
"""

import asyncio
import imaplib
from contextlib import suppress
from datetime import UTC, datetime

from evals.cases import load_cases
from sqlalchemy import func, select

from followup.config import ROOT, Settings
from followup.db.clock import save_clock
from followup.db.tables import EmailRow, EventRow, InvoiceRow, ReplyRow
from followup.demo.customers import emails_from_agent, load_scripts, send_replies
from followup.domain.clock import Clock
from followup.domain.invoice import Status
from followup.mail.imap import Inbox
from followup.services import people
from followup.services.context import Context
from followup.worker.runner import Worker
from tests.support.groq_stub import GroqStub

from .conftest import AGENT_IMAP, CUSTOMER_IMAP, FIRST_DAY, until

QUIET = {"INV-106", "INV-134"}


def expected_status() -> dict[str, Status]:
    after = {
        "promise": Status.PROMISED,
        "dispute": Status.DISPUTED,
        "paid": Status.CONFIRMING,
        "other": Status.CHASING,
    }
    found: dict[str, Status] = {}
    for case in load_cases():
        if case.group != "samples" or case.email.replying_to in QUIET:
            continue
        for number, wanted in (case.expect or {}).items():
            stop = wanted.get("topic") == "stop_emailing"
            found[number] = Status.OPTED_OUT if stop else after[wanted["kind"]]
    return found


def inbox_is_up(port: int) -> bool:
    with suppress(OSError, imaplib.IMAP4.error):
        imaplib.IMAP4("127.0.0.1", port, timeout=1).shutdown()
        return True
    return False


async def test_the_41_sample_replies(context: Context, settings: Settings, groq: GroqStub, mail_server: None) -> None:
    async def servers_up() -> bool:
        return inbox_is_up(AGENT_IMAP) and inbox_is_up(CUSTOMER_IMAP)

    await until(servers_up)
    async with context.sessions.begin() as session:
        await save_clock(session, Clock(datetime.now(UTC), FIRST_DAY, 3_600))
    # Two workers, to prove they share the work.
    workers = [Worker(settings), Worker(settings)]
    running = [asyncio.create_task(worker.run()) for worker in workers]

    async def watching() -> bool:
        return any(worker.watcher.state == "watching" for worker in workers)

    await until(watching)

    async def count(table: type, *where: object) -> int:
        async with context.sessions() as session:
            return await session.scalar(select(func.count()).select_from(table).where(*where)) or 0  # type: ignore[arg-type]

    await people.start_chasing(context)

    async def all_sent() -> bool:
        return await count(EmailRow, EmailRow.status == "sent") == 43

    await until(all_sent)

    scripts: dict[str, list[str]] = {}
    for script in load_scripts(ROOT / "data" / "sample_replies.md"):
        if script.invoices[0] not in QUIET:
            scripts.setdefault(script.invoices[0], []).append(script.text)
    inbox = await asyncio.to_thread(Inbox, settings.customer_mail)
    received = await asyncio.to_thread(lambda: list(emails_from_agent(inbox, settings.agent_mail.address)))
    assert len(received) == 43
    # In the order of the file. "Along with the other one" needs the reply before it to be read first.
    received.sort(key=lambda item: item.invoice)
    sent = await send_replies(settings, received, lambda item: scripts.get(item.invoice, []))
    assert sent == 40

    async def all_read() -> bool:
        return await count(ReplyRow, ReplyRow.status == "read") == sent

    await until(all_read, seconds=30)
    async with context.sessions() as session:
        rows = {row.number: Status(row.status) for row in await session.scalars(select(InvoiceRow))}
    wanted = expected_status()
    # Its sister invoice unsubscribed. Whichever reply was read first decides, and both endings are right.
    wanted.pop("INV-143")
    assert {number: rows[number] for number in wanted} == wanted
    assert rows["INV-106"] is Status.CHASING
    assert rows["INV-143"] in {Status.PROMISED, Status.OPTED_OUT}

    # Now let the days run: no more replies, so the rest must reach a person on their own.
    async with context.sessions.begin() as session:
        await save_clock(session, Clock(datetime.now(UTC), FIRST_DAY, 0.2))

    async def nothing_left() -> bool:
        return await count(InvoiceRow, InvoiceRow.next_at.is_not(None)) == 0

    await until(nothing_left, seconds=40)
    async with context.sessions() as session:
        emails = (await session.execute(select(EmailRow.invoice_no, EmailRow.step, EmailRow.status))).all()
        ends = {row.number: row for row in await session.scalars(select(InvoiceRow))}
    assert len({(number, step) for number, step, _ in emails}) == len(emails)
    assert sorted(step for number, step, status in emails if number == "INV-106" and status == "sent") == [1, 2, 3]
    assert ends["INV-106"].status == Status.NO_REPLY
    assert "customer has not replied" in ends["INV-106"].reason
    assert "never said when" in ends["INV-118"].reason
    assert ends["INV-101"].status == Status.PROMISE_MISSED
    assert await count(EventRow, EventRow.kind == "email_failed") == 0

    for task in running:
        task.cancel()
    await asyncio.gather(*running, return_exceptions=True)
