"""Asks a Groq model for structured output, and turns every failure into one of three kinds."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

import groq
from groq import AsyncGroq

from .quota import Observed

MAX_OUTPUT_TOKENS = 3_000


@dataclass(frozen=True, slots=True)
class Request:
    system: str
    user: str
    schema: dict[str, Any]


@dataclass(frozen=True, slots=True)
class Usage:
    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True, slots=True)
class Answer:
    text: str
    usage: Usage
    observed: Observed = field(default_factory=Observed)


class ModelError(Exception):
    """Base for everything that can go wrong with a model call."""


class ModelUnavailable(ModelError):
    """An outage, a timeout or a rate limit. The same request may work later."""

    def __init__(self, message: str, retry_after: float | None = None, *, rate_limited: bool = False) -> None:
        super().__init__(message)
        self.retry_after = retry_after
        self.rate_limited = rate_limited


class ModelAnswerUnusable(ModelError):
    """The model answered but ran out of room or broke the format."""


class ModelMisconfigured(ModelError):
    """A wrong key or model name. Nothing works until a person fixes the settings."""


class Client(Protocol):
    async def ask(self, model: str, request: Request) -> Answer: ...

    async def close(self) -> None: ...


class GroqClient:
    def __init__(self, *, api_key: str, timeout: float, base_url: str | None = None) -> None:
        # Falling back to another model beats retrying the same one, and the queue handles the rest.
        self._client = AsyncGroq(api_key=api_key, timeout=timeout, max_retries=0, base_url=base_url)

    async def ask(self, model: str, request: Request) -> Answer:
        # The gpt-oss models reason before they answer. This task needs little of it, and less is faster.
        extra: dict[str, Any] = {"reasoning_effort": "low"} if "gpt-oss" in model else {}
        try:
            raw = await self._client.chat.completions.with_raw_response.create(
                model=model,
                messages=[{"role": "system", "content": request.system}, {"role": "user", "content": request.user}],
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": "reading", "strict": True, "schema": request.schema},
                },
                max_completion_tokens=MAX_OUTPUT_TOKENS,
                **extra,
            )
            response = await raw.parse()
        except groq.RateLimitError as error:
            wait = _seconds(error.response.headers.get("retry-after"))
            raise ModelUnavailable(f"{model} is at its rate limit", wait, rate_limited=True) from error
        except (groq.AuthenticationError, groq.PermissionDeniedError, groq.NotFoundError) as error:
            raise ModelMisconfigured(f"Groq rejected the API key or the model name {model}") from error
        except (groq.BadRequestError, groq.UnprocessableEntityError) as error:
            raise ModelAnswerUnusable(f"{model} could not answer in the right format") from error
        except groq.APIError as error:
            raise ModelUnavailable(f"{model} could not be reached") from error

        choice = response.choices[0]
        if choice.finish_reason != "stop" or not choice.message.content:
            raise ModelAnswerUnusable(f"{model} stopped early ({choice.finish_reason})")
        usage = response.usage
        details = getattr(usage, "prompt_tokens_details", None)
        return Answer(
            text=choice.message.content,
            usage=Usage(
                input_tokens=usage.prompt_tokens if usage else 0,
                cached_tokens=getattr(details, "cached_tokens", 0) or 0,
                output_tokens=usage.completion_tokens if usage else 0,
            ),
            observed=read_limits(raw.headers),
        )

    async def close(self) -> None:
        await self._client.close()


def read_limits(headers: Mapping[str, str]) -> Observed:
    """Groq reports the account's real limits on every answer, so nobody has to type them in."""

    def number(name: str) -> int | None:
        value = headers.get(f"x-ratelimit-{name}", "")
        return int(value) if value.isdigit() else None

    return Observed(
        tokens_per_minute=number("limit-tokens"),
        tokens_left=number("remaining-tokens"),
        requests_per_day=number("limit-requests"),
        requests_left_today=number("remaining-requests"),
    )


def _seconds(value: str | None) -> float | None:
    try:
        return float(value) if value else None
    except ValueError:
        return None
