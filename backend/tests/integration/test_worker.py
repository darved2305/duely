"""The worker must outlive its connections and its own surprises."""

import asyncio
import imaplib
from collections.abc import Iterator
from contextlib import suppress

import pytest
from sqlalchemy.exc import OperationalError

from followup.config import Settings
from followup.db import queue
from followup.db.queue import Job
from followup.mail.imap import Fetched
from followup.services.context import Context
from followup.worker import inbox_watcher
from followup.worker.inbox_watcher import InboxWatcher
from followup.worker.runner import Worker

from .conftest import World, until


class FlakyInbox:
    """Drops the connection once at every point where a real server can."""

    uid_validity = 7
    drops: list[str]
    mail: list[Fetched]

    def __init__(self, _: object) -> None:
        self._maybe_drop("open")

    def _maybe_drop(self, moment: str) -> None:
        if moment in type(self).drops:
            type(self).drops.remove(moment)
            raise imaplib.IMAP4.abort(f"socket error: EOF during {moment}")

    def last_uid(self) -> int:
        self._maybe_drop("start")
        return 0

    def fetch_after(self, uid: int) -> Iterator[Fetched]:
        for index, item in enumerate(self.mail):
            if item.uid > uid:
                if index:
                    self._maybe_drop("fetch")
                yield item

    def wait_for_mail(self) -> None:
        self._maybe_drop("wait")

    def hang_up(self) -> None: ...


async def test_no_mail_is_lost_when_the_connection_drops_at_any_moment(
    context: Context, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(inbox_watcher, "LONGEST_WAIT", 0.05)
    raw = "From: customers@followup.local\nMessage-ID: <{0}@c>\nSubject: Re: INV-10{0}\n\nHello"
    FlakyInbox.mail = [Fetched(uid, raw.format(uid).encode()) for uid in range(1, 6)]
    FlakyInbox.drops = ["open", "start", "fetch", "wait"]
    monkeypatch.setattr(inbox_watcher, "Inbox", FlakyInbox)
    watching = asyncio.create_task(InboxWatcher(context).run())

    async def all_in() -> bool:
        from followup.db.tables import ReplyRow

        return await world.count(ReplyRow) == 5 and not FlakyInbox.drops

    await until(all_in, seconds=10)
    assert not watching.done()
    watching.cancel()


async def test_losing_the_database_in_the_middle_of_a_job_leaves_it_for_later(
    settings: Settings, context: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    worker = Worker(settings)

    async def gone(*_: object) -> None:
        raise OperationalError("select 1", {}, OSError("too many clients"))

    monkeypatch.setattr(queue, "finish", gone)
    monkeypatch.setattr(queue, "retry", gone)
    worker._handlers["send_email"] = gone
    worker._running = 1
    await worker._run_job(Job(1, "send_email", {}, 1))
    assert worker._running == 0


async def test_a_surprise_in_one_part_does_not_stop_the_worker(
    settings: Settings, context: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    worker = Worker(settings)
    runs = 0

    async def surprising() -> None:
        nonlocal runs
        runs += 1
        if runs == 1:
            raise RuntimeError("Nobody expected this")
        await asyncio.Event().wait()

    monkeypatch.setattr(worker.watcher, "run", surprising)
    running = asyncio.create_task(worker.run())

    async def restarted() -> bool:
        return runs == 2

    await until(restarted, seconds=5)
    assert not running.done()
    running.cancel()
    with suppress(asyncio.CancelledError):
        await running
