"""The API, through HTTP."""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient

from followup.api.app import create_app
from followup.config import Settings
from followup.db.tables import WorkerRow
from followup.services import people
from followup.services.context import Context

from .conftest import World


@pytest.fixture
async def http(settings: Settings, context: Context) -> AsyncIterator[AsyncClient]:
    app = create_app(settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://t") as client,
    ):
        yield client


async def test_pages_load_and_say_when_nothing_changed(http: AsyncClient) -> None:
    for path in (
        "overview",
        "invoices",
        "attention",
        "activity",
        "reading",
        "invoices/INV-101",
        "customers/sharma-traders",
    ):
        first = await http.get(f"/api/{path}")
        assert first.status_code == 200, first.text
        again = await http.get(f"/api/{path}", headers={"If-None-Match": first.headers["etag"]})
        assert (again.status_code, again.content) == (304, b"")
    etag = (await http.get("/api/overview")).headers["etag"]
    await http.post("/api/chasing", json={"invoices": ["INV-101"]})
    assert (await http.get("/api/overview", headers={"If-None-Match": etag})).status_code == 200


async def test_a_customer_has_their_own_page(http: AsyncClient) -> None:
    customer = (await http.get("/api/customers/sharma-traders")).json()
    assert [invoice["number"] for invoice in customer["invoices"]] == ["INV-101", "INV-102"]
    assert (customer["stopped"], customer["replies"]) == (False, [])
    assert (await http.get("/api/customers/nobody")).status_code == 404


async def test_a_dead_worker_is_noticed(http: AsyncClient, context: Context) -> None:
    async def beat(seconds_ago: float) -> None:
        async with context.sessions.begin() as session:
            seen = datetime.now(UTC) - timedelta(seconds=seconds_ago)
            await session.merge(WorkerRow(id="w", seen_at=seen, state={"inbox": "watching", "models": []}))

    await beat(1)
    assert (await http.get("/api/agent")).json() == {
        "workers": 1, "inbox": "watching", "models": [], "can_play_customer": True,
    }  # fmt: skip
    await beat(60)
    assert (await http.get("/api/agent")).json()["workers"] == 0


async def test_a_person_works_through_a_case(http: AsyncClient) -> None:
    await http.post("/api/chasing", json={"invoices": ["INV-135"]})
    invoice = (await http.get("/api/invoices/INV-135")).json()
    disputed = await http.post(
        "/api/invoices/INV-135/actions",
        json={"action": "mark_disputed", "version": invoice["version"], "note": "Broken"},
    )
    assert disputed.json()["actions"][0] == "resolve_dispute"
    waiting = (await http.get("/api/attention")).json()["items"]
    assert [item["number"] for item in waiting] == ["INV-135"]
    body = {"action": "resolve_dispute", "version": disputed.json()["version"], "credit": 35_000, "note": "Credit note"}
    resolved = (await http.post("/api/invoices/INV-135/actions", json=body)).json()
    assert (resolved["status"], resolved["balance"], resolved["cycle"]) == ("chasing", 385_180, 2)


@pytest.mark.parametrize(
    ("number", "body", "status"),
    [
        ("INV-101", {"action": "resume"}, 422),
        ("INV-101", {"action": "confirm_payment", "amount": 99_999_999}, 422),
        ("INV-101", {"action": "confirm_payment", "amount": -1}, 422),
        ("INV-101", {"action": "close", "note": " "}, 422),
        ("INV-101", {"action": "explode"}, 422),
        ("INV-101", {"action": "start", "version": 77}, 409),
        ("INV-999", {"action": "start"}, 404),
    ],
)
async def test_bad_requests_are_explained(http: AsyncClient, number: str, body: dict[str, object], status: int) -> None:
    response = await http.post(f"/api/invoices/{number}/actions", json={"version": 1, **body})
    assert response.status_code == status
    assert response.json()["detail"]


async def test_activity_pages_without_gaps_or_repeats(http: AsyncClient) -> None:
    await http.post("/api/chasing", json={})
    seen: list[int] = []
    before = None
    while True:
        params = {"limit": 10} | ({"before": before} if before else {})
        page = (await http.get("/api/activity", params=params)).json()
        seen += [item["id"] for item in page["items"]]
        before = page["next"]
        if not before:
            break
    assert seen == sorted(set(seen), reverse=True)
    assert len(seen) == 43


async def test_the_clock_can_change_speed_pause_and_skip(http: AsyncClient, world: World, context: Context) -> None:
    faster = (await http.patch("/api/clock", json={"seconds_per_day": 10, "paused": False})).json()
    assert (faster["seconds_per_day"], faster["paused"]) == (10, False)
    await http.patch("/api/clock", json={"paused": True})
    await people.start_chasing(context, ["INV-101"])
    invoice = (await http.get("/api/invoices/INV-101")).json()
    moved = (await http.patch("/api/clock", json={"skip_to_next": True})).json()
    assert moved["anchor_business"] >= invoice["next_at"][:19]
    assert (await http.patch("/api/clock", json={"seconds_per_day": 0})).status_code == 422


async def test_time_waits_for_the_first_chase_and_then_obeys_people(http: AsyncClient) -> None:
    async def paused() -> bool:
        clock: dict[str, bool] = (await http.get("/api/overview")).json()["clock"]
        return clock["paused"]

    assert await paused()
    await http.post("/api/chasing", json={"invoices": ["INV-101"]})
    assert not await paused()
    await http.patch("/api/clock", json={"paused": True})
    await http.post("/api/chasing", json={"invoices": ["INV-103"]})
    assert await paused()


async def test_open_pages_hear_about_changes(settings: Settings, context: Context) -> None:
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        messages = app.state.live.messages()
        assert "ready" in await anext(messages)
        await asyncio.sleep(0.3)
        await people.start_chasing(context, ["INV-101"])
        async with asyncio.timeout(3):
            assert "changed" in await anext(messages)
        await messages.aclose()


async def test_one_visitor_cannot_wear_out_a_public_copy(settings: Settings, context: Context) -> None:
    limited = settings.model_copy(update={"visitor_changes_per_minute": 2, "visitor_questions_per_minute": 1})
    app = create_app(limited)
    async with app.router.lifespan_context(app), AsyncClient(transport=ASGITransport(app), base_url="http://t") as http:

        async def change(visitor: str) -> int:
            headers = {"X-Forwarded-For": f"made-up, {visitor}"}
            return (await http.patch("/api/clock", json={"paused": True}, headers=headers)).status_code

        assert [await change("1.1.1.1") for _ in range(3)] == [200, 200, 429]
        assert await change("2.2.2.2") == 200
        assert (await http.get("/api/overview", headers={"X-Forwarded-For": "1.1.1.1"})).status_code == 200


def test_a_hosted_database_address_works_as_it_is() -> None:
    for given in ("postgres://u:p@h/d", "postgresql://u:p@h/d", "postgresql+asyncpg://u:p@h/d"):
        assert Settings(_env_file=None, database_url=given).database_url == "postgresql+asyncpg://u:p@h/d"  # type: ignore[call-arg]
