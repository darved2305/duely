"""A real SMTP and IMAP server on this machine, so everything runs without an email account.

The agent cannot tell it from Gmail: mail goes out over SMTP and comes back over IMAP. There are two inboxes,
one for the agent and one that plays every customer.
"""

import asyncio
import imaplib
import signal
import subprocess
import sys
import time
from contextlib import suppress
from email.parser import BytesParser
from pathlib import Path
from typing import Any

import structlog
from aiosmtpd.controller import Controller

from followup.config import Mailbox, Settings

log = structlog.get_logger()


class _Delivery:
    """Hands each message that arrives over SMTP to the right inbox."""

    def __init__(self, settings: Settings) -> None:
        self._agent = settings.agent_mail
        self._customers = settings.customer_mail
        self._one_at_a_time = asyncio.Lock()

    async def handle_DATA(self, _server: Any, _session: Any, envelope: Any) -> str:
        for address in envelope.rcpt_tos:
            mailbox = self._agent if address.lower() == self._agent.address.lower() else self._customers
            if mailbox is self._customers and "bounce" in address:
                return "550 5.1.1 No such user"
            try:
                async with self._one_at_a_time:
                    await asyncio.to_thread(_store, mailbox, envelope.original_content or envelope.content)
            except imaplib.IMAP4.error, OSError:
                return "451 4.3.0 Try again in a moment"
        subject = BytesParser().parsebytes(envelope.content, headersonly=True)["Subject"]
        log.info("mail.delivered", to=", ".join(envelope.rcpt_tos), subject=str(subject))
        return "250 Delivered"


def _store(mailbox: Mailbox, raw: bytes) -> None:
    imap = imaplib.IMAP4(mailbox.imap_host, mailbox.imap_port, timeout=10)
    imap.login(mailbox.address, mailbox.password.get_secret_value())
    imap.append("INBOX", "", imaplib.Time2Internaldate(time.time()), raw)
    # The message is stored by now. The server sometimes hangs up before it says goodbye, which is fine.
    with suppress(imaplib.IMAP4.error, OSError):
        imap.logout()


def _start_inbox(mailbox: Mailbox) -> subprocess.Popen[bytes]:
    command = [
        str(Path(sys.executable).with_name("pymap")),
        "--host", mailbox.imap_host, "--port", str(mailbox.imap_port), "--no-tls",
        "--no-service", "admin", "--no-service", "managesieve",
        "dict", "--demo-user", mailbox.address, "--demo-password", mailbox.password.get_secret_value(),
    ]  # fmt: skip
    return subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def serve(settings: Settings) -> None:
    if settings.agent_mail.tls or settings.customer_mail.tls:
        raise SystemExit("The .env file points at a real mail account, so the local mail server is not needed")
    # Being told to stop should also stop the two inboxes, or they would keep the ports.
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    inboxes = [_start_inbox(settings.agent_mail), _start_inbox(settings.customer_mail)]
    smtp = Controller(_Delivery(settings), hostname=settings.agent_mail.smtp_host, port=settings.agent_mail.smtp_port)
    smtp.start()
    log.info("mail.ready", smtp=settings.agent_mail.smtp_port, agent=settings.agent_mail.address)
    try:
        with suppress(KeyboardInterrupt):
            while all(inbox.poll() is None for inbox in inboxes):
                time.sleep(0.5)
            log.error("mail.stopped", hint="Another program may be using the inbox ports")
    finally:
        # A terminal and its shell often both pass the signal on. The second must not cut the clean-up short.
        for sign in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sign, signal.SIG_IGN)
        for inbox in inboxes:
            inbox.terminate()
        smtp.stop()
