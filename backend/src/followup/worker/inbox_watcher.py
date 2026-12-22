"""Watches the agent's inbox.

One worker at a time holds the inbox, through a Postgres advisory lock. If that worker dies its connection
closes, the lock is freed, and another worker takes over within seconds.
"""

import asyncio
import imaplib

import asyncpg
import structlog
from sqlalchemy.exc import SQLAlchemyError

from followup.db.engine import listen_url
from followup.mail.imap import Inbox, InboxError
from followup.services.context import Context
from followup.services.inbox import cursor, receive, set_cursor

log = structlog.get_logger()

LOCK_ID = 7_310_442
LONGEST_WAIT = 30.0
#: `imaplib` raises its own errors when a connection drops, at any point in a conversation.
LOST_CONNECTION = (
    InboxError,
    imaplib.IMAP4.error,
    OSError,
    asyncpg.PostgresError,
    asyncpg.InterfaceError,
    SQLAlchemyError,
)


class InboxWatcher:
    def __init__(self, context: Context) -> None:
        self._context = context
        self._mailbox = context.settings.agent_mail
        self.state = "off"

    async def run(self) -> None:
        if not self._mailbox.ready:
            self.state = "not set up"
            log.warning("inbox.not_set_up", hint="Set AGENT_MAIL__ADDRESS and AGENT_MAIL__PASSWORD in .env")
            return
        wait = 0.5
        while True:
            try:
                connection = await asyncpg.connect(listen_url(self._context.settings.database_url))
                try:
                    self.state = "standby"
                    await connection.execute("select pg_advisory_lock($1)", LOCK_ID)
                    await self._watch()
                finally:
                    await connection.close(timeout=2)
            except LOST_CONNECTION as error:
                # A long healthy spell ends in a quick retry. Repeated failures wait longer each time.
                wait = 0.5 if self.state == "watching" else min(wait * 2, LONGEST_WAIT)
                self.state = "reconnecting"
                log.warning("inbox.lost", error=str(error))
            await asyncio.sleep(wait)

    async def _watch(self) -> None:
        inbox = await asyncio.to_thread(Inbox, self._mailbox)
        try:
            await self._start_from_now(inbox)
            self.state = "watching"
            log.info("inbox.watching", address=self._mailbox.address)
            while True:
                await self._take_new_mail(inbox)
                await asyncio.to_thread(inbox.wait_for_mail)
        finally:
            # A thread may be waiting for mail for minutes. Without this, stopping the worker would wait with it.
            inbox.hang_up()

    async def _start_from_now(self, inbox: Inbox) -> None:
        """Mail that was in the inbox before the agent's first run is left alone."""
        known = await cursor(self._context, self._mailbox.address)
        if known is None or known.uid_validity != inbox.uid_validity:
            last = await asyncio.to_thread(inbox.last_uid)
            await set_cursor(self._context, self._mailbox.address, inbox.uid_validity, last)

    async def _take_new_mail(self, inbox: Inbox) -> None:
        known = await cursor(self._context, self._mailbox.address)
        after = known.last_uid if known else 0
        for item in await asyncio.to_thread(lambda: list(inbox.fetch_after(after))):
            await receive(
                self._context, item.raw, mailbox=self._mailbox.address, uid=item.uid, uid_validity=inbox.uid_validity
            )
            log.info("inbox.received", uid=item.uid)


async def was_sent(context: Context, message_id: str) -> bool:
    """Look in the sent folder. Only used after a crash in the middle of sending."""

    def look() -> bool:
        inbox = Inbox(context.settings.agent_mail)
        try:
            return inbox.was_sent(message_id)
        finally:
            inbox.close()

    try:
        return await asyncio.to_thread(look)
    except InboxError, imaplib.IMAP4.error, OSError:
        # Better a second reminder than a silent gap in the playbook.
        return False
