"""The smaller parts: the clock, money, mail parsing, matching and the token bucket."""

from datetime import UTC, date, datetime, timedelta
from email.message import EmailMessage

import pytest
from hypothesis import given
from hypothesis import strategies as st

from followup.agent.quota import Budget, Limits, Observed
from followup.domain.clock import Clock, end_of
from followup.domain.money import format_inr, invoices_paid_by, regroup
from followup.mail.matching import Known, match
from followup.mail.message import Outgoing, build, parse, strip_quoted

REAL = datetime(2026, 12, 24, 10, 0, tzinfo=UTC)
START = datetime(2026, 12, 22, 4, 0, tzinfo=UTC)


def test_a_fast_clock_fits_a_week_into_minutes() -> None:
    clock = Clock(REAL, START, seconds_per_day=60)
    assert clock.at(REAL + timedelta(minutes=7)) == START + timedelta(days=7)
    assert clock.real_time_of(START + timedelta(days=3)) == REAL + timedelta(minutes=3)


def test_changing_speed_or_pausing_never_makes_time_jump() -> None:
    clock = Clock(REAL, START, seconds_per_day=60)
    later = REAL + timedelta(minutes=2)
    for changed in (clock.changed(later, seconds_per_day=5), clock.changed(later, paused=True)):
        assert changed.at(later) == clock.at(later)
    assert clock.changed(later, paused=True).real_time_of(START) is None
    assert clock.moved_to(later, START).at(later) == clock.at(later)


def test_a_day_ends_at_midnight_in_india() -> None:
    assert end_of(date(2026, 12, 30)) == datetime(2026, 12, 30, 18, 30, tzinfo=UTC)


@pytest.mark.parametrize(
    ("amount", "text"),
    [
        (0, "₹0"),
        (999, "₹999"),
        (1_000, "₹1,000"),
        (167_610, "₹1,67,610"),
        (98_88_360, "₹98,88,360"),
        (12_345_678, "₹1,23,45,678"),
    ],
)
def test_indian_digit_grouping(amount: int, text: str) -> None:
    assert format_inr(amount) == text


def test_amounts_in_a_sentence_are_regrouped() -> None:
    assert regroup("Paid ₹200,000 of Rs 370900, rate ₹52.50/kg") == "Paid ₹2,00,000 of ₹3,70,900, rate ₹52.50/kg"


def test_a_sum_is_only_matched_when_there_is_one_way_to_make_it() -> None:
    assert invoices_paid_by(167_610, {"A": 584_590, "B": 35_950, "C": 131_660}) == ("B", "C")
    assert invoices_paid_by(100, {"A": 100, "B": 100}) is None
    assert invoices_paid_by(7, {"A": 100}) is None


GMAIL = """Will pay on Friday.

Thanks,
Rakesh

On Tue, 22 Dec 2026 at 10:14, Accounts Receivable <agent@example.com>
wrote:

> Dear Rakesh Sharma,
> This is a friendly reminder
"""
OUTLOOK = """Already paid.

________________________________
From: Accounts Receivable <agent@example.com>
Sent: 22 December 2026 10:14
To: Rakesh
Subject: Payment reminder
"""


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        (GMAIL, "Will pay on Friday.\n\nThanks,\nRakesh"),
        (OUTLOOK, "Already paid."),
        ("Ok\n\nSent from my iPhone", "Ok"),
        ("On Tue, Agent wrote:\n> When will you pay?\nOn 5th Jan", "On 5th Jan"),
        ("Nothing quoted", "Nothing quoted"),
    ],
)
def test_only_the_new_words_are_kept(text: str, kept: str) -> None:
    assert strip_quoted(text) == kept


def test_html_only_replies_are_readable() -> None:
    message = EmailMessage()
    message["From"], message["Subject"], message["Message-ID"] = "a@b.co", "Re: INV-101", "<1@b.co>"
    message.set_content("<style>p{}</style><p>We&#39;ll pay<br>on 5th Jan</p><div class='gmail_quote'>x</div>", "html")
    assert parse(bytes(message)).text == "We'll pay\non 5th Jan"


def test_our_emails_say_they_are_automatic_and_keep_the_thread() -> None:
    email = Outgoing("<2@x>", "Accounts", "agent@x.co", "Rakesh", "r+a@x.co", "Following up", "Dear", ("<1@x>",))
    message = build(email, REAL)
    assert message["Auto-Submitted"] == "auto-generated"
    assert message["In-Reply-To"] == "<1@x>"


def test_out_of_office_and_bounces_are_recognised() -> None:
    away = b"From: a@b.co\nMessage-ID: <9@b>\nAuto-Submitted: auto-replied\nSubject: Away\n\nBack in January"
    assert parse(away).automatic
    bounce = b"From: MAILER-DAEMON@x.co\nMessage-ID: <8@b>\nSubject: Failed\n\nNo such user\n\nMessage-ID: <sent@us>\n"
    assert parse(bounce).bounced
    assert "<sent@us>" in parse(bounce).references


KNOWN = Known(
    sent={"<sent-104>": "INV-104"},
    invoices={"INV-101": 1, "INV-102": 1, "INV-104": 2},
    addresses={"inbox+sharma@x.co": 1, "inbox+patel@x.co": 2},
)


@pytest.mark.parametrize(
    ("references", "subject", "text", "sender", "expected"),
    [
        (["<sent-104>"], "", "Paid", "someone.else@y.co", (2, "INV-104")),
        ([], "Re: inv 102", "Paid", "inbox+sharma@x.co", (1, "INV-102")),
        ([], "Payment", "INV-104 is paid", "inbox@x.co", (2, "INV-104")),
        ([], "Payment", "INV-101 and INV-102 are paid", "inbox+sharma@x.co", (1, None)),
        ([], "Hello", "We will pay", "inbox+patel@x.co", (2, None)),
        # A customer mentioning someone else's invoice stays with their own account.
        ([], "INV-104", "Paid", "inbox+sharma@x.co", (1, None)),
        # A stranger who knows an invoice number is not trusted with it.
        ([], "INV-104", "Paid", "stranger@y.co", None),
        ([], "Hello", "We will pay", "inbox@x.co", None),
    ],
)
def test_matching(
    references: list[str], subject: str, text: str, sender: str, expected: tuple[int, str | None] | None
) -> None:
    found = match(references=references, subject=subject, text=text, sender=sender, known=KNOWN)
    assert (found and (found.customer_id, found.invoice_no)) == expected


@given(st.lists(st.tuples(st.integers(1, 9_000), st.floats(0, 30)), min_size=1, max_size=60))
def test_the_budget_never_lets_more_through_than_groq_allows(calls: list[tuple[int, float]]) -> None:
    limits = Limits(requests_per_minute=10, tokens_per_minute=8_000, requests_per_day=100)
    budget, now, granted = Budget.full(limits, 0.0), 0.0, 0
    for tokens, wait in calls:
        now += wait
        budget, delay = budget.reserve(tokens, now)
        if delay == 0:
            granted += min(tokens, 8_000)
        else:
            after, again = budget.reserve(tokens, now + delay + 0.01)
            assert again == 0
            assert after.tokens >= -0.001
    assert granted <= 8_000 + now * 8_000 / 60 + 1


def test_the_budget_learns_the_real_limits_and_respects_a_refusal() -> None:
    budget = Budget.full(Limits(), 0.0)
    learned = budget.corrected(Observed(250_000, 240_000, 500_000, 499_000), 1.0)
    assert (learned.limits.tokens_per_minute, learned.tokens) == (250_000, 240_000)
    assert learned.reserve(1_000, 1.0)[1] == 0
    assert learned.blocked(30, 1.0).reserve(1_000, 2.0)[1] == pytest.approx(29)
