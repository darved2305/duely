"""What the routes share."""

import hashlib
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from followup.services import views
from followup.services.context import Context


def get_context(request: Request) -> Context:
    context: Context = request.app.state.context
    return context


type ContextOf = Annotated[Context, Depends(get_context)]


async def read_session(context: ContextOf) -> AsyncIterator[AsyncSession]:
    """One consistent picture of the database for the whole request."""
    async with context.sessions.begin() as session:
        await session.execute(text("set transaction isolation level repeatable read, read only"))
        yield session


type ReadSession = Annotated[AsyncSession, Depends(read_session)]


async def unchanged(
    request: Request, response: Response, session: ReadSession, if_none_match: Annotated[str | None, Header()] = None
) -> None:
    """Answer 304 when nothing has changed since the page last asked, before any real query runs."""
    state = f"{await views.revision(session)}|{request.url.path}?{request.url.query}"
    etag = f'"{hashlib.sha256(state.encode()).hexdigest()[:20]}"'
    if if_none_match == etag:
        raise HTTPException(304, headers={"ETag": etag})
    response.headers["ETag"] = etag
    response.headers["Cache-Control"] = "private, no-cache"
