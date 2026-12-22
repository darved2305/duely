"""A web server that speaks Groq's protocol, answers from the answer key and can fail on request.

It tests everything around the model: fallbacks, rate limits, checks and retries. It says nothing about how
well a real model reads. `evals/run.py` measures that.
"""

import asyncio
import json
from collections import Counter, deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

import uvicorn
from evals.cases import Case, load_cases
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from followup.agent.contract import Topic


def statement(case: Case, number: str, wanted: dict[str, Any], kind: str | None = None) -> dict[str, Any]:
    kind = kind or wanted["kind"]
    words = wanted.get("words", [])
    promise = wanted.get("promise", []) if kind == "promise" else []
    return {
        "invoices": [number],
        "kind": kind,
        "summary": case.email.text.split(".")[0][:90],
        "quote": case.email.text,
        "promised": [
            {"due_on": day.isoformat(), "due_words": words[index], "amount": amount}
            for index, (day, amount) in enumerate(promise)
        ],
        "depends_on": None,
        "paid_amount": wanted.get("paid_amount") if kind == "paid" else None,
        "payment_reference": wanted.get("reference") if kind == "paid" else None,
        "topic": wanted.get("topic", Topic.QUESTION) if kind == "other" else None,
        "new_contact": None,
    }


def right_answer(case: Case) -> dict[str, Any]:
    found = []
    for number, wanted in (case.expect or {}).items():
        found.append(statement(case, number, wanted))
        if wanted["kind"] == "paid" and "promise" in wanted:
            found.append(statement(case, number, wanted, "promise"))
    return {"statements": found}


WRONG_ANSWER = {
    "statements": [
        {
            "invoices": ["INV-999"], "kind": "paid", "summary": "Paid", "quote": "words that are not in the email",
            "promised": [], "depends_on": None, "paid_amount": 123_456_789, "payment_reference": None, "topic": None,
            "new_contact": None,
        }
    ]
}  # fmt: skip


@dataclass
class GroqStub:
    """`plan[model]` holds what the model does next: ok, wrong, busy, down or cut. Then it is always ok."""

    plan: dict[str, deque[str]] = field(default_factory=dict)
    asked: list[tuple[str, str]] = field(default_factory=list)
    limits: dict[str, str] = field(default_factory=lambda: {"tokens": "250000", "requests": "500000"})
    url: str = ""

    def __post_init__(self) -> None:
        self._by_text = {case.email.text: case for case in load_cases()}

    def will(self, model: str, *steps: str) -> None:
        self.plan[model] = deque(steps)

    @property
    def calls(self) -> Counter[str]:
        return Counter(model for model, _ in self.asked)

    def app(self) -> FastAPI:
        app = FastAPI()

        @app.post("/openai/v1/chat/completions")
        async def complete(request: Request) -> JSONResponse:
            body = await request.json()
            model, user = body["model"], body["messages"][-1]["content"]
            assert body["response_format"]["json_schema"]["strict"] is True
            self.asked.append((model, user))
            step = self.plan[model].popleft() if self.plan.get(model) else "ok"
            if step == "busy":
                return JSONResponse({"error": {"message": "Rate limit reached"}}, 429, {"retry-after": "2"})
            if step == "down":
                return JSONResponse({"error": {"message": "Service unavailable"}}, 503)
            line = next(line for line in user.splitlines() if line.startswith("Email: "))
            case = self._by_text.get(json.loads(line.removeprefix("Email: ")))
            answer = WRONG_ANSWER if step == "wrong" or case is None else right_answer(case)
            return JSONResponse(
                {
                    "id": "stub", "object": "chat.completion", "created": 0, "model": model,
                    "choices": [{
                        "index": 0, "finish_reason": "length" if step == "cut" else "stop",
                        "message": {"role": "assistant", "content": json.dumps(answer)},
                    }],
                    "usage": {
                        "prompt_tokens": 1700, "completion_tokens": 220, "total_tokens": 1920,
                        "prompt_tokens_details": {"cached_tokens": 1400},
                    },
                },
                headers={
                    "x-ratelimit-limit-tokens": self.limits["tokens"],
                    "x-ratelimit-remaining-tokens": self.limits["tokens"],
                    "x-ratelimit-limit-requests": self.limits["requests"],
                    "x-ratelimit-remaining-requests": self.limits["requests"],
                },
            )  # fmt: skip

        return app


@asynccontextmanager
async def running(stub: GroqStub, port: int) -> AsyncIterator[GroqStub]:
    server = uvicorn.Server(uvicorn.Config(stub.app(), port=port, log_level="error"))
    task = asyncio.create_task(server.serve())
    while not server.started:  # noqa: ASYNC110
        await asyncio.sleep(0.02)
    stub.url = f"http://127.0.0.1:{port}"
    yield stub
    server.should_exit = True
    await task
