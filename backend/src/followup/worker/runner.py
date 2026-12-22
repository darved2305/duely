"""The worker process. Run as many as you like: they share the work through Postgres."""

import asyncio
import contextlib
import os
import socket
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

import asyncpg
import structlog
from sqlalchemy import delete
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from followup.agent.reader import Reader
from followup.config import Settings
from followup.db import queue
from followup.db.clock import load_clock
from followup.db.engine import connect, listen_url, sessions
from followup.db.events import CLOCK, JOBS
from followup.db.queue import Job, TryLater
from followup.db.tables import WorkerRow
from followup.mail.smtp import Sender
from followup.services.chasing import BATCH, fire_due_timers, next_due_at
from followup.services.context import Context, build_context, build_reader
from followup.services.outbox import send_email
from followup.services.reading import read_reply

from .inbox_watcher import InboxWatcher, was_sent
from .liveness import HEARTBEAT

log = structlog.get_logger()

#: Notifications wake the loops at once. These are only the safety net.
LOST_DATABASE = (OSError, asyncpg.PostgresError, asyncpg.InterfaceError, SQLAlchemyError)
QUEUE_POLL = 2.0
TIMER_POLL = 1.0


class Worker:
    def __init__(self, settings: Settings) -> None:
        self._engine: AsyncEngine = connect(settings.database_url)
        self.context: Context = build_context(settings, sessions(self._engine))
        self.reader: Reader = build_reader(settings, self.context.sessions)
        self.sender = Sender(settings.agent_mail)
        self.watcher = InboxWatcher(self.context)
        self.id = f"{socket.gethostname()}:{os.getpid()}"
        self._running = 0
        self._work_waiting = asyncio.Event()
        self._clock_changed = asyncio.Event()
        self._handlers: dict[str, Callable[[Job], Awaitable[None]]] = {
            "send_email": self._send_email,
            "read_reply": self._read_reply,
        }

    async def run(self) -> None:
        log.info("worker.started", id=self.id, models=[model.name for model in self.reader.models])
        try:
            async with asyncio.TaskGroup() as group:
                group.create_task(self._keep_going("listen", self._listen))
                group.create_task(self._keep_going("jobs", lambda: self._run_jobs(group)))
                group.create_task(self._keep_going("timers", self._run_timers))
                group.create_task(self._keep_going("inbox", self.watcher.run))
                group.create_task(self._keep_going("heartbeat", self._heartbeat))
        finally:
            await self._say_goodbye()
            await self.sender.close()
            await self.reader.close()
            await self._engine.dispose()

    async def _keep_going(self, name: str, loop: Callable[[], Awaitable[None]]) -> None:
        """Expected trouble is handled where it happens. This is for the rest: a surprise in one part is logged
        and that part starts again, while the others carry on."""
        while True:
            try:
                return await loop()
            except Exception:
                log.exception("worker.part_failed", part=name)
                await asyncio.sleep(1)

    # Jobs

    async def _run_jobs(self, group: asyncio.TaskGroup) -> None:
        limit = self.context.settings.worker_concurrency
        while True:
            self._work_waiting.clear()
            free = limit - self._running
            jobs = await self._claim(free) if free else []
            self._running += len(jobs)
            for job in jobs:
                group.create_task(self._run_job(job))
            if len(jobs) < free or not free:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._work_waiting.wait(), QUEUE_POLL)

    async def _claim(self, limit: int) -> list[Job]:
        try:
            return await queue.claim(self.context.sessions, limit)
        except LOST_DATABASE as error:
            log.warning("queue.unreachable", error=str(error))
            return []

    async def _run_job(self, job: Job) -> None:
        try:
            await self._attempt(job)
        except LOST_DATABASE as error:
            # Nothing can be written down right now. The lease runs out and the job is picked up again.
            log.warning("job.abandoned", kind=job.kind, error=str(error)[:200])
        finally:
            self._running -= 1
            self._work_waiting.set()

    async def _attempt(self, job: Job) -> None:
        started = asyncio.get_running_loop().time()
        try:
            await self._handlers[job.kind](job)
        except TryLater as later:
            await queue.postpone(self.context.sessions, job, later)
            log.info("job.postponed", kind=job.kind, seconds=round(later.seconds, 1), reason=str(later))
        except Exception as error:
            await queue.retry(self.context.sessions, job, f"{type(error).__name__}: {error}")
            log.exception("job.failed", kind=job.kind, attempt=job.attempts, last=job.is_last_attempt)
        else:
            await queue.finish(self.context.sessions, job)
            log.info("job.done", kind=job.kind, ms=round((asyncio.get_running_loop().time() - started) * 1000))

    async def _send_email(self, job: Job) -> None:
        await send_email(self.context, self.sender, lambda message_id: was_sent(self.context, message_id), job)

    async def _read_reply(self, job: Job) -> None:
        await read_reply(self.context, self.reader, job)

    # Timers

    async def _run_timers(self) -> None:
        while True:
            self._clock_changed.clear()
            wait = TIMER_POLL
            try:
                if await fire_due_timers(self.context) == BATCH:
                    continue
                wait = await self._until_next_timer()
            except LOST_DATABASE as error:
                log.warning("timers.unreachable", error=str(error))
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._clock_changed.wait(), wait)

    async def _until_next_timer(self) -> float:
        """Sleep exactly until the next timer, so an email leaves on time even when a day lasts a second."""
        async with self.context.sessions() as session:
            due = await next_due_at(session)
            clock = await load_clock(session)
        real = clock.real_time_of(due) if due else None
        if real is None:
            return TIMER_POLL
        seconds = (real - datetime.now(UTC)).total_seconds()
        # A timer already due is being held back, for example by a reply that is still being read.
        return min(seconds, TIMER_POLL) if seconds > 0 else 0.1

    # Housekeeping

    async def _listen(self) -> None:
        wakes = {JOBS: self._work_waiting, CLOCK: self._clock_changed}
        while True:
            try:
                connection = await asyncpg.connect(listen_url(self.context.settings.database_url))
                try:
                    for channel, event in wakes.items():
                        await connection.add_listener(channel, lambda *_, event=event: event.set())
                    closed = asyncio.Event()
                    connection.add_termination_listener(lambda *_, closed=closed: closed.set())
                    await closed.wait()
                finally:
                    await connection.close(timeout=2)
            except LOST_DATABASE as error:
                log.warning("listen.lost", error=str(error))
            await asyncio.sleep(1)

    async def _heartbeat(self) -> None:
        while True:
            with contextlib.suppress(*LOST_DATABASE):
                async with self.context.sessions.begin() as session:
                    state = {
                        "inbox": self.watcher.state,
                        "models": [{"name": m.name, "resting": m.breaker.is_open} for m in self.reader.models],
                    }
                    await session.merge(WorkerRow(id=self.id, seen_at=datetime.now(UTC), state=state))
            await asyncio.sleep(HEARTBEAT)

    async def _say_goodbye(self) -> None:
        """A worker that stops cleanly is gone at once, not after its last heartbeat runs out."""
        with contextlib.suppress(*LOST_DATABASE):
            async with self.context.sessions.begin() as session:
                await session.execute(delete(WorkerRow).where(WorkerRow.id == self.id))
