"""Sends email. Connections are kept open between messages, because signing in is the slow part."""

import asyncio
from contextlib import suppress
from email.message import EmailMessage

import aiosmtplib

from followup.config import Mailbox


class MailRejected(Exception):
    """The server will never accept this message, for example because the address does not exist."""


class MailUnavailable(Exception):
    """The server cannot take it now. Try again later."""


class Sender:
    def __init__(self, mailbox: Mailbox, *, connections: int = 3) -> None:
        self._mailbox = mailbox
        self._slots = asyncio.Semaphore(connections)
        self._idle: list[aiosmtplib.SMTP] = []

    async def send(self, message: EmailMessage) -> None:
        async with self._slots:
            connection = self._idle.pop() if self._idle else None
            try:
                if connection is None or not await _is_alive(connection):
                    connection = await self._connect()
                await connection.send_message(message)
            except (aiosmtplib.SMTPRecipientsRefused, aiosmtplib.SMTPSenderRefused, aiosmtplib.SMTPDataError) as error:
                if connection:
                    self._idle.append(connection)
                raise _sort(error) from error
            except aiosmtplib.SMTPAuthenticationError as error:
                raise MailUnavailable("The mail server rejected the address or the app password") from error
            except (aiosmtplib.SMTPException, OSError) as error:
                raise MailUnavailable(f"The mail server could not be reached: {error}") from error
            self._idle.append(connection)

    async def _connect(self) -> aiosmtplib.SMTP:
        mailbox = self._mailbox
        connection = aiosmtplib.SMTP(
            hostname=mailbox.smtp_host,
            port=mailbox.smtp_port,
            use_tls=mailbox.tls and mailbox.smtp_port == 465,
            start_tls=mailbox.tls and mailbox.smtp_port != 465,
            timeout=20,
        )
        await connection.connect()
        if mailbox.tls:
            await connection.login(mailbox.address, mailbox.password.get_secret_value().replace(" ", ""))
        return connection

    async def close(self) -> None:
        while self._idle:
            with suppress(aiosmtplib.SMTPException, OSError):
                await self._idle.pop().quit()


async def _is_alive(connection: aiosmtplib.SMTP) -> bool:
    try:
        return connection.is_connected and (await connection.noop()).code == 250
    except aiosmtplib.SMTPException, OSError:
        return False


def _sort(error: aiosmtplib.SMTPException) -> Exception:
    """A 5xx answer is final, except Gmail's daily limit, which passes."""
    codes = (
        [refused.code for refused in error.recipients]
        if isinstance(error, aiosmtplib.SMTPRecipientsRefused)
        else [getattr(error, "code", 0)]
    )
    text = str(error)
    if all(code >= 500 for code in codes) and "5.4.5" not in text and "limit" not in text.lower():
        return MailRejected(f"The mail server refused this address: {text}")
    return MailUnavailable(f"The mail server asked us to wait: {text}")
