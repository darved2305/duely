"""The web API. It holds no state of its own, so any number of copies can run side by side."""

import asyncio
import contextlib
from collections.abc import AsyncIterator, Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm.exc import StaleDataError

from followup.config import ROOT, Settings, get_settings
from followup.db.engine import connect, sessions
from followup.db.reading_store import PostgresQuota
from followup.domain.invoice import NotAllowed
from followup.services.context import build_context, build_models
from followup.services.people import Conflict

from .limits import VisitorLimits
from .live import Live
from .routes import acting, playing, reading

PAGES = ROOT / "frontend" / "dist"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = connect(settings.database_url)
        app.state.context = build_context(settings, sessions(engine))
        app.state.live = Live(settings.database_url)
        app.state.models = build_models(settings, PostgresQuota(app.state.context.sessions))
        listening = asyncio.create_task(app.state.live.run())
        yield
        listening.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await listening
        for model in app.state.models:
            await model.close()
        await engine.dispose()

    app = FastAPI(title="Follow-up agent", version="1.0.0", lifespan=lifespan)
    app.add_middleware(GZipMiddleware, minimum_size=1_000)
    app.include_router(reading.router)
    app.include_router(acting.router)
    app.include_router(playing.router)

    limits = VisitorLimits(settings.visitor_changes_per_minute, settings.visitor_questions_per_minute)

    @app.middleware("http")
    async def slow_down(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        if not limits.allow(request):
            return JSONResponse({"detail": "That was a lot at once. Wait a minute and try again"}, 429)
        response = await call_next(request)
        response.headers["X-Robots-Tag"] = "noindex"
        return response

    @app.exception_handler(NotAllowed)
    async def not_allowed(_: Request, error: NotAllowed) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 422)

    @app.exception_handler(LookupError)
    async def not_found(_: Request, error: LookupError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 404)

    @app.exception_handler(Conflict)
    @app.exception_handler(StaleDataError)
    async def conflict(_: Request, error: Exception) -> JSONResponse:
        message = str(error) if isinstance(error, Conflict) else "This changed while you were looking at it"
        return JSONResponse({"detail": message}, 409)

    @app.get("/api/health", tags=["health"])
    async def health(request: Request) -> dict[str, str]:
        async with request.app.state.context.sessions() as session:
            await session.execute(text("select 1"))
        return {"status": "ok"}

    if PAGES.exists():
        _serve_pages(app)
    return app


def _serve_pages(app: FastAPI) -> None:
    """The built frontend, for running everything from one address."""
    app.mount("/assets", StaticFiles(directory=PAGES / "assets"), name="assets")

    @app.middleware("http")
    async def keep_assets(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        response = await call_next(request)
        if request.url.path.startswith("/assets/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response

    @app.get("/{path:path}", include_in_schema=False)
    async def page(path: str) -> FileResponse:
        file = (PAGES / path).resolve()
        inside = file.is_relative_to(PAGES.resolve())
        return FileResponse(file if path and inside and file.is_file() else PAGES / "index.html")
