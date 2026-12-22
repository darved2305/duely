"""One Groq model behind its rate limit and its circuit breaker."""

import time
from dataclasses import dataclass

from .groq import Answer, Client, ModelError, ModelUnavailable, Request, Usage
from .quota import Quota
from .resilience import CircuitBreaker

#: Room for the answer and the model's reasoning, counted before the real number is known.
EXPECTED_OUTPUT_TOKENS = 700
CHARACTERS_PER_TOKEN = 3.6


@dataclass(frozen=True, slots=True)
class Price:
    """US dollars for a million tokens, from console.groq.com/docs/models in December 2026."""

    input: float
    output: float
    #: Groq halves the price of cached input, on the models that support it.
    cached: float

    def cost(self, usage: Usage) -> float:
        fresh = usage.input_tokens - usage.cached_tokens
        return (fresh * self.input + usage.cached_tokens * self.cached + usage.output_tokens * self.output) / 1_000_000


PRICES = {
    "openai/gpt-oss-20b": Price(0.17, 0.36, 0.085),
    "openai/gpt-oss-120b": Price(0.33, 0.71, 0.165),
    "qwen/qwen3.8-27b": Price(0.80, 4.00, 0.80),
}


@dataclass(frozen=True, slots=True)
class Timed:
    answer: Answer
    latency_ms: int
    cost_usd: float | None


class Model:
    def __init__(self, name: str, client: Client, quota: Quota) -> None:
        self.name = name
        self.breaker = CircuitBreaker()
        self._client = client
        self._quota = quota

    async def ask(self, request: Request) -> Timed:
        """Answers, or raises ModelUnavailable straight away with how long to wait."""
        if self.breaker.is_open and not self.breaker.allow():
            raise ModelUnavailable(f"{self.name} is resting after repeated failures", self.breaker.retry_in)
        wait = await self._quota.reserve(self.name, _estimate(request))
        if wait > 0:
            raise ModelUnavailable(f"{self.name} is at its rate limit", wait, rate_limited=True)

        started = time.perf_counter()
        try:
            answer = await self._client.ask(self.name, request)
        except ModelUnavailable as error:
            if error.rate_limited:
                await self._quota.block(self.name, error.retry_after or 10.0)
            else:
                self.breaker.failed()
            raise
        except ModelError:
            self.breaker.succeeded()
            raise
        latency_ms = round((time.perf_counter() - started) * 1000)
        self.breaker.succeeded()
        await self._quota.learn(self.name, answer.observed)
        price = PRICES.get(self.name)
        return Timed(answer, latency_ms, price.cost(answer.usage) if price else None)

    async def close(self) -> None:
        await self._client.close()


def _estimate(request: Request) -> int:
    return round((len(request.system) + len(request.user)) / CHARACTERS_PER_TOKEN) + EXPECTED_OUTPUT_TOKENS
