from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from followup.config import ROOT
from followup.domain.actions import actions_for
from followup.domain.decide import Rules, decide
from followup.domain.invoice import (
    FINISHED,
    NEEDS_PERSON,
    AddressBlocked,
    Claim,
    ClaimKind,
    CloseInvoice,
    CouldNotRead,
    CustomerReplied,
    DisputeResolved,
    Happening,
    Invoice,
    NotAllowed,
    PaymentNotReceived,
    PaymentReceived,
    PersonMarkedDisputed,
    PersonRecordedPromise,
    PromisePart,
    ResumeChasing,
    StartChasing,
    Status,
    Timer,
    TimerFired,
)
from followup.services.context import load_playbook

RULES = Rules(load_playbook(ROOT / "data" / "playbook.json"))
DAY_0 = datetime(2026, 12, 22, 4, 0, tzinfo=UTC)
NEW = Invoice("INV-101", 75_090, date(2026, 11, 30))


def day(number: float) -> datetime:
    return DAY_0 + timedelta(days=number)


def after(invoice: Invoice, happening: Happening, at: float = 0) -> Invoice:
    return decide(invoice, happening, day(at), RULES).invoice


def said(kind: ClaimKind, **details: object) -> CustomerReplied:
    return CustomerReplied(Claim(kind, "What they said", **details))  # type: ignore[arg-type]


CHASING = after(NEW, StartChasing())


def test_the_playbook_runs_on_days_0_3_and_7_then_flags_silence() -> None:
    invoice, sent = CHASING, []
    while invoice.status is Status.CHASING:
        assert invoice.next_at
        moment = invoice.next_at
        decision = decide(invoice, TimerFired(), moment, RULES)
        if decision.send_step:
            sent.append((decision.send_step, (moment - DAY_0).days))
        invoice = decision.invoice
    assert sent == [(1, 0), (2, 3), (3, 7)]
    assert (moment - DAY_0).days == 10
    assert invoice.status is Status.NO_REPLY
    assert decision.title == "No reply"


def test_a_late_worker_keeps_the_gap_and_never_sends_two_emails_at_once() -> None:
    invoice = after(CHASING, TimerFired())
    late = after(invoice, TimerFired(), at=9)
    assert late.steps_sent == 2
    assert late.next_at == day(13)


def test_a_promise_stops_chasing_until_the_day_is_over_in_india() -> None:
    promised = after(CHASING, said(ClaimKind.PROMISE, promise=(PromisePart(date(2026, 12, 30)),)))
    assert promised.status is Status.PROMISED
    assert promised.next_timer is Timer.CHECK_PROMISE
    assert promised.next_at == datetime(2026, 12, 30, 18, 30, tzinfo=UTC)
    assert promised.next_at
    decision = decide(promised, TimerFired(), promised.next_at, RULES)
    assert decision.invoice.status is Status.PROMISE_MISSED
    assert "₹75,090 was promised by 30 December" in decision.reason


def test_a_promise_in_two_parts_is_checked_part_by_part() -> None:
    parts = (PromisePart(date(2027, 1, 10)), PromisePart(date(2026, 12, 28), 50_000))
    promised = after(CHASING, said(ClaimKind.PROMISE, promise=parts))
    assert promised.promise[0].amount == 50_000
    paid = after(promised, PaymentReceived(50_000), at=5)
    assert (paid.status, paid.balance) == (Status.PROMISED, 25_090)
    assert paid.promise == (PromisePart(date(2027, 1, 10)),)
    assert after(paid, PaymentReceived(25_090)).status is Status.PAID


def test_a_promise_without_a_date_is_anything_else() -> None:
    before = after(CHASING, TimerFired())
    now = after(before, said(ClaimKind.PROMISE))
    assert (now.status, now.next_at) == (Status.CHASING, before.next_at)


@pytest.mark.parametrize(
    ("kind", "status"), [(ClaimKind.DISPUTE, Status.DISPUTED), (ClaimKind.PAID, Status.CONFIRMING)]
)
def test_disputes_and_payments_stop_chasing_and_go_to_a_person(kind: ClaimKind, status: Status) -> None:
    invoice = after(CHASING, said(kind))
    assert (invoice.status, invoice.next_at, invoice.needs_person) == (status, None, True)


def test_anything_else_never_moves_the_playbook() -> None:
    before = after(CHASING, TimerFired())
    now = after(before, said(ClaimKind.OTHER))
    assert replace(now, vague_replies=0) == before


def test_a_customer_who_only_says_ok_is_not_reported_as_silent() -> None:
    invoice = after(CHASING, said(ClaimKind.OTHER))
    for moment in (0, 3, 7):
        invoice = after(invoice, TimerFired(), at=moment)
    decision = decide(invoice, TimerFired(), day(10), RULES)
    assert decision.title == "No clear answer"
    assert "never said when they will pay" in decision.reason


def test_asking_us_to_stop_wins_over_everything_else() -> None:
    claim = Claim(ClaimKind.PAID, "Paid, and stop writing", wants_to_stop=True)
    assert after(CHASING, CustomerReplied(claim)).status is Status.OPTED_OUT
    assert after(CHASING, AddressBlocked("Asked us to stop")).status is Status.OPTED_OUT


@pytest.mark.parametrize("status", [Status.DISPUTED, Status.CONFIRMING, Status.OPTED_OUT])
def test_a_later_promise_never_takes_a_case_off_a_persons_desk(status: Status) -> None:
    waiting = replace(CHASING, status=status, next_timer=None, next_at=None)
    later = after(waiting, said(ClaimKind.PROMISE, promise=(PromisePart(date(2027, 1, 5)),)))
    assert later.status is status
    assert later.promise


def test_a_disputed_invoice_the_customer_now_says_is_paid() -> None:
    disputed = after(CHASING, said(ClaimKind.DISPUTE))
    assert after(disputed, said(ClaimKind.PAID)).status is Status.CONFIRMING


def test_paid_part_and_promised_the_rest() -> None:
    parts = (PromisePart(date(2026, 12, 31)),)
    waiting = after(CHASING, said(ClaimKind.PAID, paid_amount=20_000, promise=parts))
    assert (waiting.status, waiting.claimed_amount) == (Status.CONFIRMING, 20_000)
    confirmed = after(waiting, PaymentReceived(20_000))
    assert (confirmed.status, confirmed.balance, confirmed.promise) == (Status.PROMISED, 55_090, parts)


def test_tax_deducted_at_source_can_be_written_off_with_the_payment() -> None:
    waiting = after(replace(CHASING, amount=41_500), said(ClaimKind.PAID, paid_amount=40_670))
    assert after(waiting, PaymentReceived(40_670, credit=830)).status is Status.PAID


def test_a_part_payment_with_no_date_for_the_rest_stays_with_a_person() -> None:
    decision = decide(after(CHASING, said(ClaimKind.PAID)), PaymentReceived(10_000), day(1), RULES)
    assert decision.invoice.status is Status.UNSURE
    assert "₹65,090 still owed" in decision.reason


def test_a_payment_not_received_starts_a_new_cycle_at_the_reminder() -> None:
    again = after(after(CHASING, said(ClaimKind.PAID)), PaymentNotReceived(), at=4)
    assert (again.status, again.cycle, again.steps_sent, again.next_at) == (Status.CHASING, 2, 0, day(4))


def test_a_resolved_dispute_chases_what_is_left_after_the_credit() -> None:
    disputed = after(CHASING, said(ClaimKind.DISPUTE))
    resolved = after(disputed, DisputeResolved(credit=35_000))
    assert (resolved.status, resolved.balance) == (Status.CHASING, 40_090)
    assert after(disputed, DisputeResolved(credit=75_090)).status is Status.CLOSED


@pytest.mark.parametrize("amount", [0, -5, 75_091])
def test_impossible_payments_are_refused(amount: int) -> None:
    with pytest.raises(NotAllowed):
        decide(CHASING, PaymentReceived(amount), DAY_0, RULES)


def test_a_reply_after_the_end_changes_nothing() -> None:
    paid = after(CHASING, PaymentReceived(75_090))
    assert after(paid, said(ClaimKind.DISPUTE)) == paid
    assert after(paid, CouldNotRead("Unclear")) == paid


# Whatever happens, in whatever order, these must hold.

_dates = st.dates(date(2026, 12, 1), date(2027, 3, 1))
_parts = st.lists(st.builds(PromisePart, _dates, st.none() | st.integers(1, 80_000)), max_size=3).map(tuple)
_claims = st.builds(
    Claim,
    st.sampled_from(ClaimKind),
    st.just("Said something"),
    promise=_parts,
    paid_amount=st.none() | st.integers(1, 90_000),
    wants_to_stop=st.booleans(),
)
_happenings = st.one_of(
    st.just(StartChasing()),
    st.just(TimerFired()),
    st.builds(CustomerReplied, _claims),
    st.just(CouldNotRead("Unclear")),
    st.just(AddressBlocked("Stop")),
    st.builds(PaymentReceived, st.integers(0, 80_000), st.integers(0, 5_000)),
    st.just(PaymentNotReceived()),
    st.builds(DisputeResolved, st.integers(0, 80_000)),
    st.just(ResumeChasing()),
    st.just(CloseInvoice("Done")),
    st.builds(PersonRecordedPromise, _dates, st.none() | st.integers(1, 80_000)),
    st.just(PersonMarkedDisputed()),
)


@settings(max_examples=1_500, deadline=None)
@given(st.lists(st.tuples(_happenings, st.floats(0, 4)), max_size=25))
def test_no_sequence_of_events_breaks_an_invoice(story: list[tuple[Happening, float]]) -> None:
    invoice, now, emails = NEW, DAY_0, set()
    for happening, wait in story:
        now += timedelta(days=wait)
        if isinstance(happening, TimerFired) and (invoice.next_at is None or invoice.next_at > now):
            continue
        try:
            decision = decide(invoice, happening, now, RULES)
        except NotAllowed:
            continue
        before, invoice = invoice, decision.invoice

        assert decision.title
        assert 0 <= invoice.balance <= invoice.amount
        assert (invoice.next_timer is None) == (invoice.next_at is None)
        assert (invoice.status in {Status.CHASING, Status.PROMISED}) == (invoice.next_at is not None)
        assert invoice.steps_sent <= RULES.playbook.length
        if invoice.status is Status.PAID:
            assert invoice.balance == 0
        if before.status in FINISHED:
            assert invoice == before
        if invoice.status in NEEDS_PERSON:
            assert actions_for(invoice.status)
        if decision.send_step:
            key = (invoice.cycle, decision.send_step)
            assert key not in emails
            emails.add(key)
