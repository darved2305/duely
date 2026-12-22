"""Stops calling a model that keeps failing, so an outage costs milliseconds and not timeouts."""

import time
from collections.abc import Callable


class CircuitBreaker:
    """Closed: calls go through. Open: calls are refused. After a rest, one trial call decides which."""

    def __init__(self, *, threshold: int = 3, rest: float = 20.0, now: Callable[[], float] = time.monotonic) -> None:
        self._threshold = threshold
        self._rest = rest
        self._now = now
        self._failures = 0
        self._opened_at: float | None = None
        self._trial_running = False

    @property
    def is_open(self) -> bool:
        return self._opened_at is not None

    def allow(self) -> bool:
        if self._opened_at is None:
            return True
        if self._trial_running or self._now() - self._opened_at < self._rest:
            return False
        self._trial_running = True
        return True

    def succeeded(self) -> None:
        self._failures = 0
        self._opened_at = None
        self._trial_running = False

    def failed(self) -> None:
        self._failures += 1
        self._trial_running = False
        if self._failures >= self._threshold or self._opened_at is not None:
            self._opened_at = self._now()

    @property
    def retry_in(self) -> float:
        return 0.0 if self._opened_at is None else max(self._rest - (self._now() - self._opened_at), 1.0)
