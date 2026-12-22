"""Reads one reply. This is the agent's harness: it decides which reader to use and whether to trust it.

    shortcuts -> cache -> fast model -> checks -> next model -> checks -> ... -> a person

The next model is asked for one of two reasons: the checks proved the last answer wrong, in which case it is
told what was wrong, or the last model was busy or down. If no answer passes, a person reads the email. If
every model is busy, nothing is decided and the queue tries again after the wait Groq asked for. The agent
never acts on a reading it could not verify.
"""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

from pydantic import ValidationError

from .checks import Check, check, tidy
from .contract import Reading, json_schema
from .groq import ModelAnswerUnusable, ModelUnavailable, Request, Usage
from .model import Model, Timed
from .prompt import SYSTEM, VERSION, Email, correction_message, user_message
from .shortcuts import INJECTION, read_without_model

DEFAULT_WAIT = 5.0


class Source(StrEnum):
    SHORTCUT = "shortcut"
    CACHE = "cache"
    MODEL = "model"


@dataclass(frozen=True, slots=True)
class Attempt:
    """One try at reading an email, kept so a person can see how the agent got its answer."""

    source: Source
    model: str | None
    accepted: bool
    checks: tuple[Check, ...]
    reading: Reading | None = None
    latency_ms: int = 0
    usage: Usage = field(default_factory=Usage)
    cost_usd: float | None = 0.0
    error: str | None = None


@dataclass(frozen=True, slots=True)
class ReadResult:
    reading: Reading | None
    attempts: tuple[Attempt, ...]
    #: Why a person has to read it instead.
    problem: str | None = None


class AllModelsBusy(Exception):
    """Nothing could read the email right now. Try again after `retry_after` seconds."""

    def __init__(self, retry_after: float, attempts: tuple[Attempt, ...]) -> None:
        super().__init__("Every model is busy")
        self.retry_after = retry_after
        self.attempts = attempts


class ReadingCache(Protocol):
    async def get(self, key: str) -> Reading | None: ...

    async def put(self, key: str, reading: Reading, model: str) -> None: ...


def cache_key(email: Email) -> str:
    """The same words, about the same invoices, on the same day, read by the same prompt."""
    return hashlib.sha256(json.dumps([VERSION, user_message(email)]).encode()).hexdigest()


class Reader:
    def __init__(self, models: Sequence[Model], cache: ReadingCache) -> None:
        self.models = tuple(models)
        self._cache = cache
        self._schema = json_schema()

    async def read(self, email: Email) -> ReadResult:
        if not email.text.strip():
            return ReadResult(
                None, (), "The reply has only an attachment" if email.attachments else "The reply is empty"
            )
        if INJECTION.search(email.text):
            return ReadResult(
                None, (), "The email contains instructions aimed at the agent, so it was not read by a model"
            )

        shortcut = read_without_model(email)
        if shortcut:
            checks = tuple(check(shortcut, email))
            if all(item.passed for item in checks):
                return ReadResult(shortcut, (Attempt(Source.SHORTCUT, None, True, checks, shortcut),))

        key = cache_key(email)
        cached = await self._cache.get(key)
        if cached:
            checks = tuple(check(cached, email))
            return ReadResult(cached, (Attempt(Source.CACHE, None, True, checks, cached),))

        if not self.models:
            return ReadResult(None, (), "No AI model is set up, so the agent cannot read replies")
        return await self._ask_models(email, key)

    async def _ask_models(self, email: Email, key: str) -> ReadResult:
        attempts: list[Attempt] = []
        problems: list[str] = []
        waits: list[float] = []

        for model in self.models:
            correction = correction_message(problems) if problems else ""
            try:
                timed = await model.ask(Request(SYSTEM, user_message(email) + correction, self._schema))
            except ModelUnavailable as error:
                waits.append(error.retry_after or DEFAULT_WAIT)
                attempts.append(Attempt(Source.MODEL, model.name, False, (), error=str(error)))
                continue
            except ModelAnswerUnusable as error:
                attempts.append(Attempt(Source.MODEL, model.name, False, (), error=str(error)))
                continue

            attempt = _judge(model.name, timed, email)
            attempts.append(attempt)
            if attempt.accepted and attempt.reading:
                await self._cache.put(key, attempt.reading, model.name)
                return ReadResult(attempt.reading, tuple(attempts))
            problems = [item.detail for item in attempt.checks if not item.passed] or [
                attempt.error or "Unusable answer"
            ]

        if waits:
            # At least one model has not had its say, so it is too early to bother a person.
            raise AllModelsBusy(min(waits), tuple(attempts))
        return ReadResult(None, tuple(attempts), problems[0] if problems else "No model gave a usable answer")

    async def close(self) -> None:
        for model in self.models:
            await model.close()


def _judge(name: str, timed: Timed, email: Email) -> Attempt:
    usage = timed.answer.usage
    try:
        reading = tidy(Reading.model_validate_json(timed.answer.text), email)
    except ValidationError as error:
        return Attempt(
            Source.MODEL, name, False, (), None, timed.latency_ms, usage, timed.cost_usd,
            f"The answer did not match the format ({error.error_count()} problems)",
        )  # fmt: skip
    checks = tuple(check(reading, email))
    accepted = all(item.passed for item in checks)
    return Attempt(Source.MODEL, name, accepted, checks, reading, timed.latency_ms, usage, timed.cost_usd)
