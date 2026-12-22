"""Payments, email steps, corrections, lessons and questions, through HTTP and real Postgres."""

from collections.abc import AsyncIterator
from typing import Any

import pytest
from evals.cases import load_cases
from httpx import ASGITransport, AsyncClient

from followup.agent.reader import Reader
from followup.api.app import create_app
from followup.config import ROOT, Settings
from followup.domain.invoice import Status
from followup.services import people
from followup.services.chasing import fire_due_timers
from followup.services.context import Context
from followup.services.importing import import_payments
from tests.support.groq_stub import GroqStub

from .conftest import Outbox, World
from .test_services import work

TEXTS = {case.id: case.email.text for case in load_cases()}


@pytest.fixture
async def http(settings: Settings, context: Context, groq: GroqStub) -> AsyncIterator[AsyncClient]:
    async with context.sessions.begin() as session:
        await import_payments(session, ROOT / "data" / "bank_payments.csv")
    app = create_app(settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://t") as client,
    ):
        yield client


async def payment(http: AsyncClient, payment_id: str) -> dict[str, Any]:
    items = (await http.get("/api/payments")).json()["items"]
    found: dict[str, Any] = next(item for item in items if item["id"] == payment_id)
    return found


async def confirm(http: AsyncClient, payment_id: str, **changes: object) -> int:
    row = await payment(http, payment_id)
    suggested = row["suggestion"] or {"customer_slug": row["customer_slug"], "allocations": row["allocations"]}
    body = {"version": row["version"], "customer": suggested["customer_slug"], "allocations": suggested["allocations"]}
    return (await http.post(f"/api/payments/{payment_id}/match", json=body | changes)).status_code


async def test_matching_closes_invoices_and_can_be_undone(http: AsyncClient, world: World) -> None:
    assert await confirm(http, "P07") == 204
    paid = await world.invoice("INV-119")
    assert (paid.status, paid.received, paid.credited) == (Status.PAID, 40_670, 830)

    row = await payment(http, "P07")
    assert (row["status"], row["customer"], row["advance"]) == ("matched", "Ganga Fertilisers", 0)
    body = {"version": row["version"], "status": "open"}
    assert (await http.post("/api/payments/P07/set-aside", json=body)).status_code == 204
    again = await world.invoice("INV-119")
    assert (again.status, again.balance) == (Status.UNSURE, 41_500)


async def test_a_wrong_split_is_refused_and_changes_nothing(http: AsyncClient, world: World) -> None:
    too_much = [{"invoice": "INV-101", "amount": 75_090}, {"invoice": "INV-102", "amount": 99_041}]
    assert await confirm(http, "P01", allocations=too_much) == 422
    assert await confirm(http, "P01", allocations=[{"invoice": "INV-104", "amount": 100}]) == 422
    assert await confirm(http, "P01", version=99) == 409
    assert (await world.invoice("INV-101")).received == 0


async def test_money_that_fits_nothing_is_kept_as_an_advance(http: AsyncClient) -> None:
    assert await confirm(http, "P01", allocations=[{"invoice": "INV-101", "amount": 75_090}]) == 204
    assert (await payment(http, "P01"))["advance"] == 99_040


async def test_all_the_certain_payments_at_once(http: AsyncClient, world: World) -> None:
    assert (await http.post("/api/payments/match-certain")).json() == {"matched": 9}
    assert (await http.post("/api/payments/match-certain")).json() == {"matched": 0}
    items = (await http.get("/api/payments")).json()["items"]
    received = sum(part["amount"] for item in items for part in item["allocations"])
    invoices = (await http.get("/api/invoices")).json()["items"]
    assert received == sum(invoice["received"] for invoice in invoices) == 2_290_080
    assert (await world.invoice("INV-126")).status is Status.PAID


async def test_teaching_a_name_makes_the_next_match_certain(http: AsyncClient) -> None:
    assert (await payment(http, "P05"))["suggestion"]["strength"] == "likely"
    body = {"kind": "name", "customer": "coastal-cold-chain", "alias": "CCC Logistics"}
    assert (await http.post("/api/lessons", json=body)).status_code == 204
    assert (await payment(http, "P05"))["suggestion"]["strength"] == "certain"
    [lesson] = (await http.get("/api/lessons")).json()["items"]
    assert (await http.delete(f"/api/lessons/{lesson['id']}")).status_code == 204
    assert (await payment(http, "P05"))["suggestion"]["strength"] == "likely"


async def test_a_claim_shows_the_money_already_in_the_bank(
    http: AsyncClient, context: Context, world: World, reader: Reader, outbox: Outbox
) -> None:
    await _reply(context, world, reader, outbox, "INV-104", TEXTS["5"])
    assert (await world.invoice("INV-104")).status is Status.CONFIRMING
    [found] = (await http.get("/api/invoices/INV-104/bank")).json()["items"]
    assert (found["id"], found["suggestion"]["strength"]) == ("P16", "certain")
    assert "gave us this reference" in found["suggestion"]["clues"][0]["text"]


async def test_changed_steps_apply_to_one_customer_and_the_rest_keep_theirs(
    http: AsyncClient, context: Context, world: World, reader: Reader, outbox: Outbox
) -> None:
    steps = [
        {"name": "Hello", "day": 0, "subject": "About {invoice_no}", "body": "Rs {amount_inr}"},
        {"name": "Last call", "day": 2, "subject": "Last: {invoice_no}", "body": "Please pay"},
    ]
    assert (await http.put("/api/playbooks/sharma-traders", json={"steps": steps})).status_code == 204
    await people.start_chasing(context, ["INV-101", "INV-103"])
    for day in (0, 2, 3):
        await world.go_to(day)
        await fire_due_timers(context)
        await work(context, reader, outbox)
    sent = sorted((mail["Subject"]) for mail in outbox.sent)
    assert sent == ["About INV-101", "Following up: INV-103", "Last: INV-101", "Payment reminder: INV-103"]
    await world.go_to(5)
    await fire_due_timers(context)
    assert (await world.invoice("INV-101")).status is Status.NO_REPLY

    assert (await http.delete("/api/playbooks/sharma-traders")).status_code == 204
    assert (await http.get("/api/playbooks")).json()["customers"] == {}


@pytest.mark.parametrize(
    "steps",
    [
        [{"name": "A", "day": 1, "subject": "S", "body": "B"}],
        [{"name": "A", "day": 0, "subject": "S", "body": "B"}, {"name": "B", "day": 0, "subject": "S", "body": "B"}],
        [{"name": "A", "day": 0, "subject": "S {bank_password}", "body": "B"}],
        [{"name": " ", "day": 0, "subject": "S", "body": "B"}],
    ],
)
async def test_steps_that_would_not_work_are_refused(http: AsyncClient, steps: list[dict[str, object]]) -> None:
    response = await http.put("/api/playbooks/everyone", json={"steps": steps})
    assert response.status_code == 422
    assert response.json()["detail"]


async def test_removing_steps_in_the_middle_of_a_chase_is_safe(
    http: AsyncClient, context: Context, world: World, reader: Reader, outbox: Outbox
) -> None:
    await people.start_chasing(context, ["INV-101"])
    for day in (0, 3):
        await world.go_to(day)
        await fire_due_timers(context)
        await work(context, reader, outbox)
    only = [{"name": "Only", "day": 0, "subject": "S", "body": "B"}]
    assert (await http.put("/api/playbooks/everyone", json={"steps": only})).status_code == 204
    await world.go_to(7)
    await fire_due_timers(context)
    assert (await world.invoice("INV-101")).status is Status.NO_REPLY


async def test_correcting_a_reading_moves_the_invoice_and_teaches_the_agent(
    http: AsyncClient, context: Context, world: World, reader: Reader, outbox: Outbox, groq: GroqStub
) -> None:
    await _reply(context, world, reader, outbox, "INV-108", TEXTS["9"])
    [reply] = (await http.get("/api/replies")).json()["items"]
    assert (reply["statements"][0]["kind"], reply["corrected"]) == ("other", False)
    body = {
        "invoice": "INV-108", "kind": "promise", "due_on": "2026-12-29",
        "lesson": "“Forwarding to our finance team” means they pay within a week",
    }  # fmt: skip
    assert (await http.post(f"/api/replies/{reply['id']}/correct", json=body)).status_code == 204
    invoice = await world.invoice("INV-108")
    assert (invoice.status, str(invoice.promise[0].due_on)) == (Status.PROMISED, "2026-12-29")
    detail = (await http.get(f"/api/replies/{reply['id']}")).json()
    assert (detail["corrected"], detail["statements"][0]["kind"], len(detail["attempts"])) == (True, "promise", 1)

    # The next email from this customer is read with the note. Other customers are not affected.
    [reminder] = await world.emails("INV-108")
    await world.get_mail(TEXTS["9"] + " Again.", answering=reminder.message_id)
    await work(context, reader, outbox)
    assert "Notes from your own team" in groq.asked[-1][1]
    assert "within a week" in groq.asked[-1][1]
    [lesson] = (await http.get("/api/lessons")).json()["items"]
    assert lesson["customer"] == "Mehta Logistics"


async def test_correcting_back_to_nothing_starts_the_chase_again(
    http: AsyncClient, context: Context, world: World, reader: Reader, outbox: Outbox
) -> None:
    await _reply(context, world, reader, outbox, "INV-103", TEXTS["3"])
    [reply] = (await http.get("/api/replies")).json()["items"]
    body = {"invoice": "INV-103", "kind": "other"}
    assert (await http.post(f"/api/replies/{reply['id']}/correct", json=body)).status_code == 204
    invoice = await world.invoice("INV-103")
    assert (invoice.status, invoice.cycle) == (Status.CHASING, 2)
    wrong = {"invoice": "INV-104", "kind": "dispute"}
    assert (await http.post(f"/api/replies/{reply['id']}/correct", json=wrong)).status_code == 404


async def test_starting_later_and_starting_again(http: AsyncClient, world: World) -> None:
    started = await http.post("/api/chasing", json={"invoices": ["INV-101"], "on": "2027-01-04"})
    assert started.json() == {"started": 1}
    invoice = await world.invoice("INV-101")
    assert invoice.next_at
    assert invoice.next_at.isoformat() == "2027-01-04T04:00:00+00:00"
    current = (await http.get("/api/invoices/INV-101")).json()
    await http.post("/api/invoices/INV-101/actions", json={"action": "stop", "version": current["version"]})
    assert (await world.invoice("INV-101")).status is Status.UNSURE
    assert (await http.post("/api/chasing", json={"invoices": ["INV-101"]})).json() == {"started": 1}
    assert (await world.invoice("INV-101")).status is Status.CHASING


async def test_questions_are_answered_from_the_database(http: AsyncClient) -> None:
    async def ask(question: str) -> dict[str, Any]:
        found: dict[str, Any] = (await http.post("/api/ask", json={"question": question})).json()
        return found

    most = await ask("Who owes the most?")
    assert most["text"] == "Annapurna Foods owes the most, ₹12,72,240 of the ₹98,88,360 that is open."
    assert "₹75,090 is still owed" in (await ask("what about inv 101?"))["text"]
    assert (await ask("What about INV-999"))["text"] == "There is no invoice INV-999."
    assert (await ask("Which disputes are open?"))["text"] == "No invoice is in dispute."
    assert "never act on a question" in (await ask("Mark INV-101 as paid"))["note"]


async def _reply(context: Context, world: World, reader: Reader, outbox: Outbox, number: str, text: str) -> None:
    await people.start_chasing(context, [number])
    await world.go_to(0)
    await fire_due_timers(context)
    await work(context, reader, outbox)
    reminder = (await world.emails(number))[-1]
    await world.get_mail(text, answering=reminder.message_id)
    await work(context, reader, outbox)
