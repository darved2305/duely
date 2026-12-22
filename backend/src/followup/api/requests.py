"""What the page can ask for. Each action carries only the fields it needs."""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from followup.domain import invoice as domain
from followup.domain.actions import Action

type Rupees = Annotated[int, Field(ge=0, le=10**12)]
type Note = Annotated[str, Field(max_length=500)]


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class _Act(_Request):
    #: The version the person was looking at.
    version: int
    note: Note = ""


class Start(_Act):
    action: Literal[Action.START]

    def happening(self) -> domain.Happening:
        return domain.StartChasing()


class ConfirmPayment(_Act):
    action: Literal[Action.CONFIRM_PAYMENT]
    amount: Rupees
    credit: Rupees = 0

    def happening(self) -> domain.Happening:
        return domain.PaymentReceived(self.amount, self.credit, self.note)


class NotReceived(_Act):
    action: Literal[Action.NOT_RECEIVED]

    def happening(self) -> domain.Happening:
        return domain.PaymentNotReceived(self.note)


class ResolveDispute(_Act):
    action: Literal[Action.RESOLVE_DISPUTE]
    credit: Rupees = 0

    def happening(self) -> domain.Happening:
        return domain.DisputeResolved(self.credit, self.note)


class Resume(_Act):
    action: Literal[Action.RESUME]

    def happening(self) -> domain.Happening:
        return domain.ResumeChasing(self.note)


class RecordPromise(_Act):
    action: Literal[Action.RECORD_PROMISE]
    due_on: date
    amount: Rupees | None = None

    def happening(self) -> domain.Happening:
        return domain.PersonRecordedPromise(self.due_on, self.amount, self.note)


class MarkDisputed(_Act):
    action: Literal[Action.MARK_DISPUTED]

    def happening(self) -> domain.Happening:
        return domain.PersonMarkedDisputed(self.note)


class Close(_Act):
    action: Literal[Action.CLOSE]
    note: Annotated[str, Field(min_length=1, max_length=500)]

    def happening(self) -> domain.Happening:
        return domain.CloseInvoice(self.note)


class Stop(_Act):
    action: Literal[Action.STOP]

    def happening(self) -> domain.Happening:
        return domain.StopChasing(self.note)


type ActRequest = Annotated[
    Stop | Start | ConfirmPayment | NotReceived | ResolveDispute | Resume | RecordPromise | MarkDisputed | Close,
    Field(discriminator="action"),
]


class StartMany(_Request):
    #: Leave out to start every invoice that has not been started.
    invoices: Annotated[list[str], Field(min_length=1, max_length=1000)] | None = None
    #: The day the first email goes out. Leave out for now.
    on: date | None = None


class ChangeContact(_Request):
    email: Annotated[str, Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)]


class AssignReply(_Request):
    invoice: str


class ChangeClock(_Request):
    #: From one second a day to real time.
    seconds_per_day: Annotated[float, Field(ge=1, le=86_400)] | None = None
    paused: bool | None = None
    #: Jump straight to the next thing that is due.
    skip_to_next: bool = False


class CorrectReading(_Request):
    invoice: str
    kind: domain.ClaimKind
    wants_to_stop: bool = False
    due_on: date | None = None
    amount: Annotated[int, Field(gt=0, le=10**12)] | None = None
    #: What the agent should remember for next time.
    lesson: Annotated[str, Field(min_length=1, max_length=200)] | None = None


class Split(_Request):
    invoice: str
    amount: Rupees
    credit: Rupees = 0
    credit_reason: Literal["TDS", "Credit note"] | None = None


class MatchPayment(_Request):
    version: int
    customer: str
    allocations: Annotated[list[Split], Field(max_length=50)]
    remember: bool = False


class SetAside(_Request):
    version: int
    status: Literal["open", "unidentified", "not_customer"]


class EditStep(_Request):
    name: Annotated[str, Field(max_length=60)]
    day: Annotated[int, Field(ge=0, le=365)]
    subject: Annotated[str, Field(max_length=200)]
    body: Annotated[str, Field(max_length=4000)]


class EditSteps(_Request):
    steps: Annotated[list[EditStep], Field(min_length=1, max_length=10)]


class Teach(_Request):
    kind: Literal["reading", "name"]
    text: Annotated[str, Field(max_length=200)] = ""
    customer: str | None = None
    alias: Annotated[str, Field(min_length=3, max_length=80)] | None = None


class ChangeLesson(_Request):
    text: Annotated[str, Field(min_length=1, max_length=200)]


class Ask(_Request):
    question: Annotated[str, Field(min_length=1, max_length=300)]


class PlayCustomer(_Request):
    text: Annotated[str, Field(min_length=1, max_length=1500)]
