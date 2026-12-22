"""Each promise the design makes, tested against real Postgres."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest
from evals.cases import load_cases
from sqlalchemy import select, update

from followup.agent.quota import Limits, Observed
from followup.agent.reader import Reader
from followup.db import queue
from followup.db.queue import Job, TryLater, add_job, claim
from followup.db.reading_store import PostgresQuota
from followup.db.tables import AttemptRow, EmailRow, JobRow, ReplyRow, StatementRow
from followup.domain.invoice import NotAllowed, PaymentReceived, ResumeChasing, Status
from followup.mail.smtp import MailRejected, MailUnavailable
from followup.services import people, views
from followup.services.chasing import fire_due_timers
from followup.services.context import Context
from followup.services.outbox import send_email
from followup.services.reading import read_reply
from tests.support.groq_stub import GroqStub

from .conftest import Outbox, World

TEXTS = {case.id: case.email.text for case in load_cases()}


async def never_sent(_: str) -> bool:
    return False


async def work(context: Context, reader: Reader, outbox: Outbox) -> None:
    """Run every waiting job, as a worker would."""
    while jobs := await claim(context.sessions, 50):
        for job in jobs:
            if job.kind == "send_email":
                await send_email(context, outbox, never_sent, job)  # type: ignore[arg-type]
            else:
                await read_reply(context, reader, job)
            await queue.finish(context.sessions, job)


@pytest.fixture
async def chase(context: Context, reader: Reader, outbox: Outbox, world: World):  # type: ignore[no-untyped-def]
    async def run(day: float) -> None:
        await world.go_to(day)
        await fire_due_timers(context)
        await work(context, reader, outbox)

    return run


async def test_a_quiet_invoice_goes_through_the_whole_playbook(context, world, chase, outbox) -> None:  # type: ignore[no-untyped-def]
    await people.start_chasing(context, ["INV-101"])
    for day in (0, 1, 3, 5, 7, 9, 10):
        await chase(day)
    assert [message["Subject"] for message in outbox.sent] == [
        "Payment reminder: INV-101",
        "Following up: INV-101",
        "Final notice: INV-101 overdue",
    ]
    assert "Rs 75,090, due on 30 November 2026" in outbox.sent[0].get_content()
    assert outbox.sent[2]["References"].split() == [message["Message-ID"] for message in outbox.sent[:2]]
    assert (await world.invoice("INV-101")).status is Status.NO_REPLY
    titles = [event.title for event in await world.events("INV-101")]
    assert titles == ["Chasing started", "Reminder sent", "Follow-up sent", "Final notice sent", "No reply"]


async def test_many_workers_never_send_the_same_email_twice(context, world, outbox) -> None:  # type: ignore[no-untyped-def]
    await people.start_chasing(context)
    await asyncio.gather(*(fire_due_timers(context) for _ in range(6)))

    async def worker() -> None:
        while jobs := await claim(context.sessions, 3):
            for job in jobs:
                await send_email(context, outbox, never_sent, job)
                await queue.finish(context.sessions, job)

    await asyncio.gather(*(worker() for _ in range(8)))
    ids = [message["Message-ID"] for message in outbox.sent]
    assert len(ids) == len(set(ids)) == 43


async def test_a_crash_after_sending_does_not_send_again(context, world, outbox) -> None:  # type: ignore[no-untyped-def]
    await people.start_chasing(context, ["INV-101"])
    await fire_due_timers(context)
    async with context.sessions.begin() as session:
        await session.execute(update(EmailRow).values(status="sending"))
    [job] = await claim(context.sessions, 1)

    async def it_went_out(_: str) -> bool:
        return True

    await send_email(context, outbox, it_went_out, job)
    assert outbox.sent == []
    assert (await world.emails("INV-101"))[0].status == "sent"


async def test_a_dead_workers_job_is_picked_up_by_another(context) -> None:  # type: ignore[no-untyped-def]
    async with context.sessions.begin() as session:
        add_job(session, "send_email", {})
    [job] = await claim(context.sessions, 1)
    assert await claim(context.sessions, 1) == []
    async with context.sessions.begin() as session:
        await session.execute(update(JobRow).values(lease_until=datetime.now(UTC) - timedelta(seconds=1)))
    [again] = await claim(context.sessions, 1)
    assert (again.id, again.attempts) == (job.id, 2)


async def test_one_customers_replies_are_read_in_order(context) -> None:  # type: ignore[no-untyped-def]
    async with context.sessions.begin() as session:
        for number in range(3):
            add_job(session, "read_reply", {"n": number}, lane="customer:1")
            await session.flush()
        add_job(session, "read_reply", {"n": 9}, lane="customer:2")
    first = await claim(context.sessions, 10)
    assert [job.payload["n"] for job in first] == [0, 9]
    await queue.finish(context.sessions, first[0])
    assert [job.payload["n"] for job in await claim(context.sessions, 10)] == [1]


async def test_failures_back_off_and_waiting_for_groq_is_not_a_failure(context) -> None:  # type: ignore[no-untyped-def]
    async with context.sessions.begin() as session:
        add_job(session, "read_reply", {})
    [job] = await claim(context.sessions, 1)
    await queue.postpone(context.sessions, job, TryLater(30, "Busy"))
    async with context.sessions() as session:
        row = await session.get_one(JobRow, job.id)
        assert (row.status, row.attempts) == ("waiting", 0)
    await queue.retry(context.sessions, Job(job.id, job.kind, {}, queue.MAX_ATTEMPTS), "Broken")
    async with context.sessions() as session:
        assert (await session.get_one(JobRow, job.id)).status == "dead"


async def test_a_reply_waiting_to_be_read_holds_back_the_next_email(context, world, chase, reader, outbox) -> None:  # type: ignore[no-untyped-def]
    await people.start_chasing(context, ["INV-101"])
    await chase(0)
    [reminder] = await world.emails("INV-101")
    await world.get_mail(TEXTS["1"], answering=reminder.message_id)
    await world.go_to(3)
    assert await fire_due_timers(context) == 0
    await work(context, reader, outbox)
    assert (await world.invoice("INV-101")).status is Status.PROMISED
    assert len(outbox.sent) == 1


async def test_an_email_already_queued_is_cancelled_when_the_customer_answers(  # type: ignore[no-untyped-def]
    context, world, chase, reader, outbox
) -> None:
    await people.start_chasing(context, ["INV-103"])
    await chase(0)
    [reminder] = await world.emails("INV-103")
    await world.go_to(3)
    await fire_due_timers(context)
    await world.get_mail(TEXTS["3"], answering=reminder.message_id)
    jobs = sorted(await claim(context.sessions, 10), key=lambda job: job.kind)
    assert [job.kind for job in jobs] == ["read_reply", "send_email"]
    await read_reply(context, reader, jobs[0])
    await send_email(context, outbox, never_sent, jobs[1])
    assert [email.status for email in await world.emails("INV-103")] == ["sent", "cancelled"]
    assert len(outbox.sent) == 1


async def test_the_same_email_delivered_twice_is_read_once(context, world, chase, reader, outbox, groq) -> None:  # type: ignore[no-untyped-def]
    await people.start_chasing(context, ["INV-104"])
    await chase(0)
    [reminder] = await world.emails("INV-104")
    for _ in range(3):
        await world.get_mail(TEXTS["5"], answering=reminder.message_id, message_id="<same@patel>")
    await work(context, reader, outbox)
    assert await world.count(ReplyRow) == 1
    assert groq.calls.total() == 1


async def test_the_other_one_uses_the_date_already_promised(context, world, chase, reader, outbox, groq) -> None:  # type: ignore[no-untyped-def]
    await people.start_chasing(context, ["INV-101", "INV-102"])
    await chase(0)
    for number, key in (("INV-101", "1"), ("INV-102", "2")):
        [reminder] = await world.emails(number)
        await world.get_mail(TEXTS[key], answering=reminder.message_id)
    await work(context, reader, outbox)
    assert "INV-101: ₹75,090, was due 30 November 2026, already promised for 30 December 2026" in groq.asked[1][1]
    first, second = await world.invoice("INV-101"), await world.invoice("INV-102")
    assert first.promise[0].due_on == second.promise[0].due_on


async def test_asking_us_to_stop_covers_every_invoice_at_that_address(context, world, chase, reader, outbox) -> None:  # type: ignore[no-untyped-def]
    await people.start_chasing(context, ["INV-142", "INV-143"])
    await chase(0)
    reminder = (await world.emails("INV-142"))[0]
    await world.get_mail("Unsubscribe", answering=reminder.message_id)
    await work(context, reader, outbox)
    assert (await world.invoice("INV-142")).status is Status.OPTED_OUT
    assert (await world.invoice("INV-143")).status is Status.OPTED_OUT
    await chase(3)
    assert len(outbox.sent) == 2

    await people.act(context, "INV-143", ResumeChasing("They called and agreed"))
    await chase(3.1)
    assert len(outbox.sent) == 3


async def test_an_address_outside_the_allowed_list_is_never_written_to(context, world, chase, outbox) -> None:  # type: ignore[no-untyped-def]
    await people.change_contact(context, "INV-101", "real.person@company.com")
    await people.start_chasing(context, ["INV-101"])
    await chase(0)
    assert outbox.sent == []
    assert (await world.invoice("INV-101")).status is Status.UNSURE


async def test_mail_problems(context, world, chase, outbox) -> None:  # type: ignore[no-untyped-def]
    await people.start_chasing(context, ["INV-101"])
    outbox.fail_with = [MailUnavailable("Down")]
    with pytest.raises(MailUnavailable):
        await chase(0)
    # The next step waits until this email has really gone out.
    await world.go_to(4)
    assert await fire_due_timers(context) == 0
    async with context.sessions.begin() as session:
        await session.execute(update(JobRow).values(status="waiting", run_at=datetime.now(UTC)))
    outbox.fail_with = [MailRejected("No such user")]
    [job] = await claim(context.sessions, 1)
    await send_email(context, outbox, never_sent, job)
    invoice = await world.invoice("INV-101")
    assert (invoice.status, invoice.next_at) == (Status.UNSURE, None)


async def test_a_bounce_and_an_out_of_office(context, world, chase, reader, outbox, groq) -> None:  # type: ignore[no-untyped-def]
    await people.start_chasing(context, ["INV-101", "INV-103"])
    await chase(0)
    bounced, away = (await world.emails("INV-101"))[0], (await world.emails("INV-103"))[0]
    await world.get_mail("No such user", sender="mailer-daemon@followup.local", answering=bounced.message_id)
    await world.get_mail("Back on Monday", answering=away.message_id, headers={"Auto-Submitted": "auto-replied"})
    await work(context, reader, outbox)
    assert (await world.invoice("INV-101")).status is Status.UNSURE
    assert (await world.invoice("INV-103")).status is Status.CHASING
    assert groq.calls.total() == 0


async def test_an_email_from_a_stranger_waits_for_a_person(context, world, chase, reader, outbox) -> None:  # type: ignore[no-untyped-def]
    await people.start_chasing(context, ["INV-128"])
    await chase(0)
    await world.get_mail(TEXTS["28"], subject="INV-128", sender="stranger@else.co")
    await world.get_mail("Big sale", sender="noreply@shop.co")
    async with context.sessions() as session:
        [stray] = await session.scalars(select(ReplyRow))
    assert stray.status == "unmatched"
    assert (await world.invoice("INV-128")).status is Status.CHASING
    await people.assign_reply(context, stray.id, "INV-128")
    await work(context, reader, outbox)
    assert (await world.invoice("INV-128")).status is Status.CONFIRMING
    with pytest.raises(NotAllowed):
        await people.dismiss_reply(context, stray.id)


async def test_groq_falling_over_model_by_model(context, world, chase, reader, outbox, groq: GroqStub) -> None:  # type: ignore[no-untyped-def]
    await people.start_chasing(context, ["INV-106"])
    await chase(0)
    [reminder] = await world.emails("INV-106")
    groq.will("openai/gpt-oss-20b", "busy")
    groq.will("openai/gpt-oss-120b", "wrong")
    await world.get_mail(TEXTS["7"], answering=reminder.message_id)
    await work(context, reader, outbox)
    assert (await world.invoice("INV-106")).status is Status.DISPUTED
    async with context.sessions() as session:
        attempts = (await session.scalars(select(AttemptRow).order_by(AttemptRow.id))).all()
    assert [(item.model, item.accepted) for item in attempts] == [
        ("openai/gpt-oss-20b", False),
        ("openai/gpt-oss-120b", False),
        ("qwen/qwen3.8-27b", True),
    ]


async def test_with_all_of_groq_down_the_reply_waits_and_then_goes_to_a_person(  # type: ignore[no-untyped-def]
    context, world, chase, reader, groq: GroqStub
) -> None:
    await people.start_chasing(context, ["INV-106"])
    await chase(0)
    [reminder] = await world.emails("INV-106")
    for model in ("openai/gpt-oss-20b", "openai/gpt-oss-120b", "qwen/qwen3.8-27b"):
        groq.will(model, "down", "down")
    await world.get_mail(TEXTS["7"], answering=reminder.message_id)
    [job] = await claim(context.sessions, 1)
    with pytest.raises(TryLater):
        await read_reply(context, reader, job)
    assert (await world.invoice("INV-106")).status is Status.CHASING
    async with context.sessions.begin() as session:
        await session.execute(update(ReplyRow).values(received_at=datetime.now(UTC) - timedelta(hours=1)))
    await read_reply(context, reader, job)
    assert (await world.invoice("INV-106")).status is Status.UNSURE


async def test_an_email_shows_before_it_is_read_and_says_when_it_will_be(context, world, chase) -> None:  # type: ignore[no-untyped-def]
    await people.start_chasing(context, ["INV-106"])
    await chase(0)
    [reminder] = await world.emails("INV-106")

    async def look() -> tuple[str, dict[str, object]]:
        async with context.sessions() as session:
            page = await views.invoice_detail(session, "INV-106")
            assert page
            return await views.revision(session), page

    before, _ = await look()
    await world.get_mail(TEXTS["7"], answering=reminder.message_id)
    arrived, page = await look()
    [reply] = page["conversation"]  # type: ignore[misc]
    assert arrived != before
    assert (reply["status"], reply["statement"], reply["read_again_at"]) == ("waiting", None, None)

    [job] = await claim(context.sessions, 1)
    await queue.postpone(context.sessions, job, TryLater(600, "Every Groq model is busy"))
    waiting, page = await look()
    assert waiting != arrived
    assert page["conversation"][0]["read_again_at"] > datetime.now(UTC) + timedelta(minutes=9)  # type: ignore[index]


async def test_a_wrong_answer_from_every_model_changes_nothing_but_asks_a_person(  # type: ignore[no-untyped-def]
    context, world, chase, reader, outbox, groq: GroqStub
) -> None:
    await people.start_chasing(context, ["INV-106"])
    await chase(0)
    [reminder] = await world.emails("INV-106")
    for model in ("openai/gpt-oss-20b", "openai/gpt-oss-120b", "qwen/qwen3.8-27b"):
        groq.will(model, "wrong")
    await world.get_mail(TEXTS["7"], answering=reminder.message_id)
    await work(context, reader, outbox)
    assert (await world.invoice("INV-106")).status is Status.UNSURE
    assert await world.count(StatementRow) == 0


async def test_workers_share_one_rate_limit(context) -> None:  # type: ignore[no-untyped-def]
    limits = Limits(requests_per_minute=600, tokens_per_minute=10_000, requests_per_day=10_000)
    quotas = [PostgresQuota(context.sessions, limits) for _ in range(5)]
    waits = await asyncio.gather(*(quotas[index % 5].reserve("m", 1_000) for index in range(30)))
    assert waits.count(0) in {10, 11}
    await quotas[0].learn("m", Observed(tokens_per_minute=250_000, tokens_left=250_000))
    assert await quotas[1].reserve("m", 1_000) == 0
    await quotas[2].block("m", 20)
    assert await quotas[3].reserve("m", 1_000) == pytest.approx(20, abs=1)


async def test_a_double_click_acts_once_and_a_stale_page_is_refused(context, world) -> None:  # type: ignore[no-untyped-def]
    await people.start_chasing(context, ["INV-119"])
    pay = PaymentReceived(10_000)
    await asyncio.gather(*(people.act(context, "INV-119", pay, key="click-1") for _ in range(4)))
    assert (await world.invoice("INV-119")).received == 10_000
    with pytest.raises(people.Conflict):
        await people.act(context, "INV-119", pay, version=1, key="click-2")
    with pytest.raises(people.Conflict):
        await people.act(context, "INV-119", PaymentReceived(5), key="click-1")


async def test_the_daily_limit_postpones(context, world, outbox) -> None:  # type: ignore[no-untyped-def]
    small = Context(context.settings.model_copy(update={"emails_per_day": 1}), context.sessions, context.rules)
    await people.start_chasing(context, ["INV-101", "INV-103"])
    await fire_due_timers(context)
    first, second = await claim(context.sessions, 2)
    await send_email(small, outbox, never_sent, first)
    with pytest.raises(TryLater):
        await send_email(small, outbox, never_sent, second)
    assert json.dumps(len(outbox.sent)) == "1"
