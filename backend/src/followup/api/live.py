"""Pushes "something changed" to open pages over server-sent events.

The API keeps one LISTEN connection however many pages are open. Pages then ask for what they show, and the
ETag makes that free when their part did not change.
"""

import asyncio
import contextlib
from collections.abc import AsyncIterator
from datetime import UTC, datetime

import asyncpg
import structlog

from followup.db.engine import listen_url
from followup.db.events import CHANGED

log = structlog.get_logger()

#: A burst of changes becomes one message.
SETTLE = 0.12
KEEP_ALIVE = 15.0


class Live:
    def __init__(self, database_url: str) -> None:
        self._url = listen_url(database_url)
        self._pages: set[asyncio.Event] = set()

    async def run(self) -> None:
        while True:
            try:
                connection = await asyncpg.connect(self._url)
                closed = asyncio.Event()
                connection.add_termination_listener(lambda *_, closed=closed: closed.set())
                await connection.add_listener(CHANGED, lambda *_: self._wake())
                # Anything that happened while disconnected was missed, so every page checks once.
                self._wake()
                await closed.wait()
            except (OSError, asyncpg.PostgresError, asyncpg.InterfaceError) as error:
                log.warning("live.lost", error=str(error))
            await asyncio.sleep(1)

    def _wake(self) -> None:
        for page in self._pages:
            page.set()

    async def messages(self) -> AsyncIterator[str]:
        page = asyncio.Event()
        self._pages.add(page)
        try:
            # The page sets its clock by this. It cannot come with cached data, which may be minutes old.
            yield f"retry: 1000\nevent: ready\ndata: {datetime.now(UTC).timestamp() * 1000:.0f}\n\n"
            while True:
                changed = False
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(page.wait(), KEEP_ALIVE)
                    changed = True
                if not changed:
                    yield ": still here\n\n"
                    continue
                await asyncio.sleep(SETTLE)
                page.clear()
                yield "event: changed\ndata: {}\n\n"
        finally:
            self._pages.discard(page)
