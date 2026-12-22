"""What an invoice can be, and what can happen to it."""

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum


class Status(StrEnum):
    NOT_STARTED = "not_started"
    CHASING = "chasing"
    PROMISED = "promised"
    # The next six wait for a person.
    PROMISE_MISSED = "promise_missed"
    DISPUTED = "disputed"
    CONFIRMING = "confirming"
    NO_REPLY = "no_reply"
    OPTED_OUT = "opted_out"
    UNSURE = "unsure"
    # The next two are finished.
    PAID = "paid"
    CLOSED = "closed"


NEEDS_PERSON = frozenset(
    {
        Status.PROMISE_MISSED,
        Status.DISPUTED,
        Status.CONFIRMING,
        Status.NO_REPLY,
        Status.OPTED_OUT,
        Status.UNSURE,
    }
)
FINISHED = frozenset({Status.PAID, Status.CLOSED})


class Timer(StrEnum):
    """What the agent does next with an invoice, at `next_at`."""

    SEND_STEP = "send_step"
    FLAG_SILENCE = "flag_silence"
    CHECK_PROMISE = "check_promise"


@dataclass(frozen=True, slots=True)
class PromisePart:
    """Part of a promise. No amount means "whatever is left"."""

    due_on: date
    amount: int | None = None
    is_estimate: bool = False


@dataclass(frozen=True, slots=True)
class Invoice:
    number: str
    amount: int
    due_on: date
    status: Status = Status.NOT_STARTED
    received: int = 0
    credited: int = 0
    cycle: int = 0
    steps_sent: int = 0
    chasing_since: datetime | None = None
    next_timer: Timer | None = None
    next_at: datetime | None = None
    promise: tuple[PromisePart, ...] = ()
    #: Replies in this cycle that did not say when the money will come.
    vague_replies: int = 0
    #: What the customer says they paid, until a person confirms it.
    claimed_amount: int | None = None

    @property
    def balance(self) -> int:
        return self.amount - self.received - self.credited

    @property
    def needs_person(self) -> bool:
        return self.status in NEEDS_PERSON

    @property
    def finished(self) -> bool:
        return self.status in FINISHED


class ClaimKind(StrEnum):
    PROMISE = "promise"
    DISPUTE = "dispute"
    PAID = "paid"
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class Claim:
    """What one reply says about one invoice, after the reading has been checked."""

    kind: ClaimKind
    summary: str
    promise: tuple[PromisePart, ...] = ()
    #: Set when the customer said they paid only part of the balance.
    paid_amount: int | None = None
    depends_on: str | None = None
    wants_to_stop: bool = False


# Things that can happen to an invoice.


@dataclass(frozen=True, slots=True)
class StartChasing:
    #: When the first email goes out. Now, unless a person chose a later day.
    at: datetime | None = None


@dataclass(frozen=True, slots=True)
class TimerFired:
    pass


@dataclass(frozen=True, slots=True)
class CustomerReplied:
    claim: Claim


@dataclass(frozen=True, slots=True)
class CouldNotRead:
    """The agent could not read a reply safely, or an email bounced."""

    reason: str


@dataclass(frozen=True, slots=True)
class AddressBlocked:
    """The only address we have for this customer asked us to stop."""

    reason: str


@dataclass(frozen=True, slots=True)
class PaymentReceived:
    amount: int
    credit: int = 0
    note: str = ""


@dataclass(frozen=True, slots=True)
class PaymentNotReceived:
    note: str = ""


@dataclass(frozen=True, slots=True)
class PaymentUndone:
    """A person matched a bank payment to the wrong invoice."""

    amount: int
    credit: int = 0


@dataclass(frozen=True, slots=True)
class ReadingCorrected:
    """A person read the reply and says what it really means."""

    claim: Claim


@dataclass(frozen=True, slots=True)
class StopChasing:
    note: str = ""


@dataclass(frozen=True, slots=True)
class DisputeResolved:
    credit: int = 0
    note: str = ""


@dataclass(frozen=True, slots=True)
class ResumeChasing:
    note: str = ""


@dataclass(frozen=True, slots=True)
class CloseInvoice:
    note: str = ""


@dataclass(frozen=True, slots=True)
class PersonRecordedPromise:
    due_on: date
    amount: int | None = None
    note: str = ""


@dataclass(frozen=True, slots=True)
class PersonMarkedDisputed:
    note: str = ""


type Happening = (
    StartChasing
    | TimerFired
    | CustomerReplied
    | CouldNotRead
    | AddressBlocked
    | PaymentReceived
    | PaymentNotReceived
    | PaymentUndone
    | ReadingCorrected
    | StopChasing
    | DisputeResolved
    | ResumeChasing
    | CloseInvoice
    | PersonRecordedPromise
    | PersonMarkedDisputed
)


@dataclass(frozen=True, slots=True)
class Decision:
    """The outcome of one happening: the invoice as it now stands, and why."""

    invoice: Invoice
    title: str
    reason: str
    send_step: int | None = None
    data: dict[str, object] = field(default_factory=dict)


class NotAllowed(Exception):
    """The action makes no sense for the invoice as it stands."""
