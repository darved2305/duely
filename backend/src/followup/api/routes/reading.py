"""Everything the pages show."""

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from followup.api.dependencies import ContextOf, ReadSession, unchanged
from followup.api.routes.playing import can_play
from followup.services import more_views, views
from followup.services.playbooks import all_playbooks, chased_with

router = APIRouter(prefix="/api", tags=["read"])
cached = APIRouter(dependencies=[Depends(unchanged)])

type EventKind = Literal["email_sent", "email_failed", "reply_read", "status_changed", "person_acted"]


@cached.get("/overview")
async def overview(session: ReadSession) -> dict[str, Any]:
    return await views.overview(session)


@cached.get("/invoices")
async def invoices(
    session: ReadSession, after: str | None = None, limit: Annotated[int, Query(ge=1, le=500)] = 500
) -> dict[str, Any]:
    return await views.invoices(session, after=after, limit=limit)


@cached.get("/invoices/{number}")
async def invoice(session: ReadSession, number: str) -> dict[str, Any]:
    found = await views.invoice_detail(session, number)
    if found is None:
        raise HTTPException(404, f"There is no invoice {number}")
    return found


@cached.get("/customers/{slug}")
async def customer(session: ReadSession, slug: str) -> dict[str, Any]:
    found = await views.customer_detail(session, slug)
    if found is None:
        raise HTTPException(404, "There is no such customer")
    return found


@cached.get("/attention")
async def attention(session: ReadSession) -> dict[str, Any]:
    return await views.attention(session)


@cached.get("/activity")
async def activity(
    session: ReadSession,
    before: int | None = None,
    kind: EventKind | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = views.PAGE,
) -> dict[str, Any]:
    return await views.activity(session, before=before, kind=kind, limit=limit)


@cached.get("/reading")
async def reading(session: ReadSession) -> dict[str, Any]:
    return await views.reading_stats(session)


@cached.get("/playbooks")
async def playbooks(session: ReadSession, context: ContextOf) -> dict[str, Any]:
    return await all_playbooks(session, context)


@cached.get("/playbooks/{owner}/running")
async def running(session: ReadSession, owner: str) -> dict[str, int]:
    return {"invoices": await chased_with(session, owner)}


@cached.get("/replies")
async def replies(session: ReadSession) -> dict[str, Any]:
    return await more_views.replies(session)


@cached.get("/replies/{reply_id}")
async def reply(session: ReadSession, reply_id: UUID) -> dict[str, Any]:
    found = await more_views.reply_detail(session, reply_id)
    if found is None:
        raise HTTPException(404, "There is no such reply")
    return found


@cached.get("/payments")
async def payments(session: ReadSession) -> dict[str, Any]:
    return await more_views.payments(session)


@cached.get("/invoices/{number}/bank")
async def bank_payments_for(session: ReadSession, number: str) -> dict[str, Any]:
    return {"items": await more_views.in_the_bank_for(session, number)}


@cached.get("/lessons")
async def lessons(session: ReadSession) -> dict[str, Any]:
    return await more_views.lessons(session)


@router.get("/agent")
async def agent(session: ReadSession, context: ContextOf) -> dict[str, Any]:
    return {**await views.agent_state(session), "can_play_customer": can_play(context.settings)}


@router.get("/live")
async def live(request: Request) -> StreamingResponse:
    return StreamingResponse(
        request.app.state.live.messages(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


router.include_router(cached)
