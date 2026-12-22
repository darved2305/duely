"""Everything a person can do."""

from dataclasses import asdict
from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Body, Header, HTTPException, Request

from followup.agent.ask import understand
from followup.agent.groq import ModelMisconfigured, ModelUnavailable
from followup.api.dependencies import ContextOf
from followup.api.requests import (
    ActRequest,
    Ask,
    AssignReply,
    ChangeClock,
    ChangeContact,
    ChangeLesson,
    CorrectReading,
    EditSteps,
    MatchPayment,
    SetAside,
    StartMany,
    Teach,
)
from followup.db.clock import load_clock, save_clock
from followup.domain.bank import Allocation
from followup.domain.playbook import Step
from followup.services import bank, lessons, people, playbooks, views
from followup.services.answers import CANNOT, answer
from followup.services.chasing import next_due_at
from followup.services.correcting import correct_reading

router = APIRouter(prefix="/api", tags=["act"])


@router.post("/invoices/{number}/actions")
async def act(
    context: ContextOf,
    number: str,
    request: Annotated[ActRequest, Body()],
    idempotency_key: Annotated[str | None, Header(max_length=100)] = None,
) -> dict[str, Any]:
    await people.act(context, number, request.happening(), version=request.version, key=idempotency_key)
    async with context.sessions() as session:
        return await views.invoice_detail(session, number) or {}


@router.put("/invoices/{number}/contact", status_code=204)
async def change_contact(context: ContextOf, number: str, request: ChangeContact) -> None:
    await people.change_contact(context, number, request.email)


@router.post("/chasing")
async def start_chasing(context: ContextOf, request: StartMany) -> dict[str, int]:
    return {"started": await people.start_chasing(context, request.invoices, on=request.on)}


@router.post("/replies/{reply_id}/assign", status_code=204)
async def assign_reply(context: ContextOf, reply_id: UUID, request: AssignReply) -> None:
    await people.assign_reply(context, reply_id, request.invoice)


@router.post("/replies/{reply_id}/dismiss", status_code=204)
async def dismiss_reply(context: ContextOf, reply_id: UUID) -> None:
    await people.dismiss_reply(context, reply_id)


@router.patch("/clock")
async def change_clock(context: ContextOf, request: ChangeClock) -> dict[str, Any]:
    async with context.sessions.begin() as session:
        clock = await load_clock(session, lock=True)
        now = datetime.now(UTC)
        clock = clock.changed(now, seconds_per_day=request.seconds_per_day, paused=request.paused)
        if request.skip_to_next and (due := await next_due_at(session)):
            clock = clock.moved_to(now, due)
        await save_clock(session, clock)
        return views.clock_view(clock)


@router.post("/replies/{reply_id}/correct", status_code=204)
async def correct(context: ContextOf, reply_id: UUID, request: CorrectReading) -> None:
    await correct_reading(
        context, reply_id, invoice_no=request.invoice, kind=request.kind, wants_to_stop=request.wants_to_stop,
        due_on=request.due_on, amount=request.amount, lesson=request.lesson,
    )  # fmt: skip


@router.post("/payments/match-certain")
async def match_certain(context: ContextOf) -> dict[str, int]:
    return {"matched": await bank.match_all_certain(context)}


@router.post("/payments/{payment_id}/match", status_code=204)
async def match_payment(context: ContextOf, payment_id: str, request: MatchPayment) -> None:
    split = [
        Allocation(item.invoice, item.amount, item.credit, item.credit_reason if item.credit else None)
        for item in request.allocations
        if item.amount or item.credit
    ]
    await bank.match_payment(
        context, payment_id, customer_slug=request.customer, allocations=split, version=request.version,
        remember=request.remember,
    )  # fmt: skip


@router.post("/payments/{payment_id}/set-aside", status_code=204)
async def set_aside(context: ContextOf, payment_id: str, request: SetAside) -> None:
    await bank.set_aside(context, payment_id, status=request.status, version=request.version)


@router.put("/playbooks/{owner}", status_code=204)
async def save_steps(context: ContextOf, owner: str, request: EditSteps) -> None:
    steps = [Step(number, item.name, item.day, item.subject, item.body) for number, item in enumerate(request.steps, 1)]
    await playbooks.save_steps(context, owner, steps)


@router.delete("/playbooks/{owner}", status_code=204)
async def reset_steps(context: ContextOf, owner: str) -> None:
    await playbooks.reset_steps(context, owner)


@router.post("/lessons", status_code=204)
async def teach(context: ContextOf, request: Teach) -> None:
    if request.kind == "reading" and not request.text:
        raise HTTPException(422, "Write what the agent should know")
    await lessons.teach_by_hand(
        context, kind=request.kind, text=request.text, customer_slug=request.customer, alias=request.alias
    )


@router.patch("/lessons/{lesson_id}", status_code=204)
async def change_lesson(context: ContextOf, lesson_id: int, request: ChangeLesson) -> None:
    await lessons.change_lesson(context, lesson_id, request.text)


@router.delete("/lessons/{lesson_id}", status_code=204)
async def forget_lesson(context: ContextOf, lesson_id: int) -> None:
    await lessons.forget_lesson(context, lesson_id)


@router.post("/ask")
async def ask(context: ContextOf, request: Request, question: Ask) -> dict[str, Any]:
    try:
        understood = await understand(question.question, request.app.state.models)
    except ModelUnavailable as error:
        raise HTTPException(503, "Groq is busy right now. Try again in a moment") from error
    except ModelMisconfigured as error:
        raise HTTPException(503, str(error)) from error
    if understood is None and not request.app.state.models:
        raise HTTPException(503, "Add a Groq key to ask in your own words. The suggested questions work without one")
    async with context.sessions() as session:
        found = await answer(session, understood) if understood else CANNOT
    return asdict(found)
