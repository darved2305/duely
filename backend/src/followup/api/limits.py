"""Keeps one visitor of a public copy from wearing it out for everyone else."""

import time
from collections import OrderedDict

from fastapi import Request

MINUTE = 60.0
MOST_VISITORS = 5_000


class VisitorLimits:
    """Counts each visitor's requests in the current minute. Reading is never limited."""

    def __init__(self, changes: int, questions: int) -> None:
        self._changes = changes
        self._questions = questions
        self._seen: OrderedDict[tuple[str, str], tuple[float, int]] = OrderedDict()

    def allow(self, request: Request) -> bool:
        if request.method in {"GET", "HEAD", "OPTIONS"}:
            return True
        # Both of these make Groq read something.
        asking = request.url.path == "/api/ask" or request.url.path.endswith("/play-customer")
        most = self._questions if asking else self._changes
        if most == 0:
            return True
        key = (_visitor(request), "ask" if asking else "change")
        now = time.monotonic()
        started, count = self._seen.pop(key, (now, 0))
        if now - started >= MINUTE:
            started, count = now, 0
        self._seen[key] = (started, count + 1)
        if len(self._seen) > MOST_VISITORS:
            self._seen.popitem(last=False)
        return count < most


def _visitor(request: Request) -> str:
    """The host's proxy adds the real address at the end. Anything before it could be made up by the visitor."""
    forwarded = request.headers.get("x-forwarded-for", "")
    return forwarded.rsplit(",", 1)[-1].strip() or (request.client.host if request.client else "unknown")
