"""Reads an inbox. The server pushes new mail (IDLE), so a reply is noticed at once and not at the next poll.

`imaplib` blocks, so callers run these methods in a thread.
"""

import imaplib
import re
import socket
from collections.abc import Iterator
from contextlib import suppress
from dataclasses import dataclass

from followup.config import Mailbox

IDLE_SECONDS = 240


@dataclass(frozen=True, slots=True)
class Fetched:
    uid: int
    raw: bytes


class InboxError(Exception):
    pass


class Inbox:
    def __init__(self, mailbox: Mailbox) -> None:
        self._mailbox = mailbox
        try:
            if mailbox.tls:
                self._imap: imaplib.IMAP4 = imaplib.IMAP4_SSL(mailbox.imap_host, mailbox.imap_port, timeout=30)
            else:
                self._imap = imaplib.IMAP4(mailbox.imap_host, mailbox.imap_port, timeout=30)
            self._imap.login(mailbox.address, mailbox.password.get_secret_value().replace(" ", ""))
            self._select("INBOX")
            # imaplib forgets this once it has been read.
            _, validity = self._imap.response("UIDVALIDITY")
            self.uid_validity = int(validity[0]) if validity and validity[0] else 0
        except (imaplib.IMAP4.error, OSError) as error:
            raise InboxError(f"Could not open the inbox: {error}") from error

    def _select(self, folder: str) -> None:
        status, _ = self._imap.select(f'"{folder}"')
        if status != "OK":
            raise InboxError(f"Could not open the folder {folder}")

    def last_uid(self) -> int:
        _, data = self._imap.uid("search", "ALL")
        uids = (data[0] or b"").split() if data else []
        return int(uids[-1]) if uids else 0

    def fetch_after(self, uid: int) -> Iterator[Fetched]:
        _, data = self._imap.uid("search", "UID", f"{uid + 1}:*")
        for found in sorted(int(item) for item in ((data[0] or b"").split() if data else [])):
            # "n:*" always returns the newest message, even when it is older than n.
            if found <= uid:
                continue
            _, parts = self._imap.uid("fetch", str(found), "(BODY.PEEK[])")
            raw = next((part[1] for part in parts if isinstance(part, tuple)), None)
            if raw:
                yield Fetched(found, raw)

    def wait_for_mail(self, seconds: float = IDLE_SECONDS) -> None:
        """Returns when something arrives, or after `seconds`."""
        if "IDLE" not in self._imap.capabilities:
            self._imap.noop()
            return
        with self._imap.idle(duration=seconds) as idler:
            for kind, _ in idler:
                if kind in {"EXISTS", "RECENT"}:
                    return

    def was_sent(self, message_id: str) -> bool:
        """Whether a message is in the sent folder. Answers "did that go out?" after a crash."""
        if not re.fullmatch(r"<[\w.@+-]+>", message_id):
            return False
        try:
            self._select(self._mailbox.sent_folder)
            _, data = self._imap.uid("search", "HEADER", "Message-ID", f'"{message_id}"')
            return bool(data and data[0])
        finally:
            self._select("INBOX")

    def hang_up(self) -> None:
        """Cut the line without waiting. Safe to call while another thread is blocked in `wait_for_mail`."""
        with suppress(OSError):
            self._imap.socket().shutdown(socket.SHUT_RDWR)

    def close(self) -> None:
        with suppress(imaplib.IMAP4.error, OSError):
            self._imap.logout()
