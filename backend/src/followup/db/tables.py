"""The database. Postgres holds the business data, the job queue, the shared rate limits and the activity log,
so one transaction can change an invoice, write down why, and queue the email that follows from it."""

from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid7

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    MetaData,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {datetime: DateTime(timezone=True), dict[str, Any]: JSONB, list[Any]: JSONB}  # noqa: RUF012


class CustomerRow(Base):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)
    slug: Mapped[str] = mapped_column(unique=True)
    contact_name: Mapped[str]
    #: Where mail really goes. In a demo this is a test inbox.
    email: Mapped[str] = mapped_column(index=True)
    #: The placeholder address from invoices.csv.
    listed_email: Mapped[str]


class InvoiceRow(Base):
    """`version` rises with every change, so two people can never overwrite each other's decision."""

    __tablename__ = "invoices"
    __table_args__ = (
        CheckConstraint("received >= 0 and credited >= 0 and received + credited <= amount", name="not_overpaid"),
        CheckConstraint("(next_timer is null) = (next_at is null)", name="timer_complete"),
        # The scheduler's only query. Finished and waiting invoices are not in the index at all.
        Index("ix_invoices_due", "next_at", postgresql_where=text("next_at is not null")),
        Index("ix_invoices_status", "status"),
    )

    number: Mapped[str] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True)
    invoiced_on: Mapped[date]
    due_on: Mapped[date]
    amount: Mapped[int] = mapped_column(BigInteger)
    received: Mapped[int] = mapped_column(BigInteger, default=0)
    credited: Mapped[int] = mapped_column(BigInteger, default=0)
    status: Mapped[str]
    #: Why it has this status, in words a person can read.
    reason: Mapped[str] = mapped_column(default="")
    cycle: Mapped[int] = mapped_column(default=0)
    steps_sent: Mapped[int] = mapped_column(default=0)
    chasing_since: Mapped[datetime | None]
    next_timer: Mapped[str | None]
    next_at: Mapped[datetime | None]
    promise: Mapped[list[Any]] = mapped_column(default=list)
    vague_replies: Mapped[int] = mapped_column(default=0)
    claimed_amount: Mapped[int | None] = mapped_column(BigInteger)
    version: Mapped[int] = mapped_column(default=0)
    status_since: Mapped[datetime | None]
    last_reply_id: Mapped[UUID | None]

    customer: Mapped[CustomerRow] = relationship(lazy="joined", innerjoin=True)

    __mapper_args__ = {"version_id_col": version}  # noqa: RUF012


class SuppressedAddressRow(Base):
    """Addresses that asked us to stop. Checked again at the moment of sending."""

    __tablename__ = "suppressed_addresses"

    address: Mapped[str] = mapped_column(primary_key=True)
    reason: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class EmailRow(Base):
    """The outbox. A row is written in the same transaction as the decision to send it."""

    __tablename__ = "emails"
    __table_args__ = (
        # One email for each step of each cycle, no matter how often anything is retried.
        UniqueConstraint("invoice_no", "cycle", "step"),
        Index("ix_emails_unsent", "invoice_no", postgresql_where=text("status in ('queued', 'sending')")),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid7)
    invoice_no: Mapped[str] = mapped_column(ForeignKey("invoices.number"))
    cycle: Mapped[int]
    step: Mapped[int]
    step_name: Mapped[str]
    step_day: Mapped[int] = mapped_column(default=0, server_default="0")
    to_address: Mapped[str]
    subject: Mapped[str]
    body: Mapped[str]
    message_id: Mapped[str] = mapped_column(unique=True)
    #: queued, sending, sent, cancelled or failed
    status: Mapped[str] = mapped_column(default="queued")
    problem: Mapped[str | None]
    business_at: Mapped[datetime]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    sent_at: Mapped[datetime | None]


class ReplyRow(Base):
    __tablename__ = "replies"
    __table_args__ = (Index("ix_replies_unread", "customer_id", postgresql_where=text("status = 'waiting'")),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid7)
    message_id: Mapped[str] = mapped_column(unique=True)
    from_address: Mapped[str]
    subject: Mapped[str]
    text: Mapped[str]
    attachments: Mapped[list[Any]] = mapped_column(default=list)
    automatic: Mapped[bool] = mapped_column(default=False)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"))
    invoice_no: Mapped[str | None] = mapped_column(ForeignKey("invoices.number"))
    matched_by: Mapped[str | None]
    #: waiting, read, person, unmatched or dismissed
    status: Mapped[str]
    #: A person said the agent had misread it.
    corrected: Mapped[bool] = mapped_column(default=False, server_default="false")
    received_at: Mapped[datetime] = mapped_column(server_default=func.now())
    business_at: Mapped[datetime]
    read_at: Mapped[datetime | None]


class StatementRow(Base):
    """What one reply said about one invoice."""

    __tablename__ = "statements"

    reply_id: Mapped[UUID] = mapped_column(ForeignKey("replies.id"), primary_key=True)
    invoice_no: Mapped[str] = mapped_column(ForeignKey("invoices.number"), primary_key=True, index=True)
    kind: Mapped[str]
    topic: Mapped[str | None]
    summary: Mapped[str]
    quote: Mapped[str]
    details: Mapped[dict[str, Any]] = mapped_column(default=dict)


class AttemptRow(Base):
    """Every try at reading a reply: which model, how long, what it cost and which checks it passed."""

    __tablename__ = "attempts"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    reply_id: Mapped[UUID] = mapped_column(ForeignKey("replies.id"), index=True)
    source: Mapped[str]
    model: Mapped[str | None]
    accepted: Mapped[bool]
    checks: Mapped[list[Any]]
    reading: Mapped[dict[str, Any] | None]
    error: Mapped[str | None]
    latency_ms: Mapped[int]
    input_tokens: Mapped[int]
    cached_tokens: Mapped[int]
    output_tokens: Mapped[int]
    cost_usd: Mapped[float | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)


class CachedReadingRow(Base):
    __tablename__ = "cached_readings"

    key: Mapped[str] = mapped_column(primary_key=True)
    reading: Mapped[dict[str, Any]]
    model: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class EventRow(Base):
    """The activity log. Only ever added to."""

    __tablename__ = "events"
    __table_args__ = (Index("ix_events_invoice_no_id", "invoice_no", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    #: email_sent, email_failed, reply_read, status_changed, person_acted or system
    kind: Mapped[str]
    #: agent, customer or person
    actor: Mapped[str]
    title: Mapped[str]
    reason: Mapped[str]
    invoice_no: Mapped[str | None] = mapped_column(ForeignKey("invoices.number"))
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"))
    reply_id: Mapped[UUID | None] = mapped_column(ForeignKey("replies.id"))
    email_id: Mapped[UUID | None] = mapped_column(ForeignKey("emails.id"))
    status_before: Mapped[str | None]
    status_after: Mapped[str | None]
    at: Mapped[datetime] = mapped_column(server_default=func.now())
    business_at: Mapped[datetime]


class JobRow(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        Index("ix_jobs_ready", "run_at", "id", postgresql_where=text("status = 'waiting'")),
        Index("ix_jobs_lane", "lane", "id", postgresql_where=text("status in ('waiting', 'running')")),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    kind: Mapped[str]
    payload: Mapped[dict[str, Any]]
    #: Jobs in one lane run one at a time and in order. Everything else runs side by side.
    lane: Mapped[str | None]
    #: waiting, running, done or dead
    status: Mapped[str] = mapped_column(default="waiting", server_default="waiting")
    attempts: Mapped[int] = mapped_column(default=0, server_default="0")
    run_at: Mapped[datetime] = mapped_column(server_default=func.now())
    lease_until: Mapped[datetime | None]
    last_error: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class BankPaymentRow(Base):
    """One line of the bank statement."""

    __tablename__ = "bank_payments"

    id: Mapped[str] = mapped_column(primary_key=True)
    received_on: Mapped[date]
    amount: Mapped[int] = mapped_column(BigInteger)
    reference: Mapped[str]
    narration: Mapped[str]
    #: open, matched, unidentified or not_customer
    status: Mapped[str] = mapped_column(default="open", server_default="open", index=True)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"))
    version: Mapped[int] = mapped_column(default=0, server_default="0")

    __mapper_args__ = {"version_id_col": version}  # noqa: RUF012


class AllocationRow(Base):
    """The part of a bank payment that settles one invoice."""

    __tablename__ = "allocations"

    payment_id: Mapped[str] = mapped_column(ForeignKey("bank_payments.id"), primary_key=True)
    invoice_no: Mapped[str] = mapped_column(ForeignKey("invoices.number"), primary_key=True, index=True)
    amount: Mapped[int] = mapped_column(BigInteger)
    #: Settled without money, such as TDS or a credit note.
    credit: Mapped[int] = mapped_column(BigInteger, default=0)
    credit_reason: Mapped[str | None]


class LessonRow(Base):
    """Something a person taught the agent."""

    __tablename__ = "lessons"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    #: reading: a note for reading replies. name: how a customer appears on the bank statement.
    kind: Mapped[str]
    text: Mapped[str]
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"), index=True)
    alias: Mapped[str | None]
    source: Mapped[str]
    times_used: Mapped[int] = mapped_column(default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class PlaybookRow(Base):
    """Email steps a person has changed. Without a row, playbook.json applies."""

    __tablename__ = "playbooks"

    #: A customer's slug, or "everyone".
    owner: Mapped[str] = mapped_column(primary_key=True)
    steps: Mapped[list[Any]]


class IdempotencyRow(Base):
    """Answers to actions already taken, so a double click or a retried request changes nothing."""

    __tablename__ = "idempotency_keys"

    key: Mapped[str] = mapped_column(primary_key=True)
    request: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class ModelBudgetRow(Base):
    __tablename__ = "model_budgets"

    model: Mapped[str] = mapped_column(primary_key=True)
    requests_per_minute: Mapped[int]
    tokens_per_minute: Mapped[int]
    requests_per_day: Mapped[int]
    requests: Mapped[float]
    tokens: Mapped[float]
    requests_today: Mapped[float]
    updated_at: Mapped[float]
    blocked_until: Mapped[float] = mapped_column(default=0.0)


class ClockRow(Base):
    __tablename__ = "clock"
    __table_args__ = (CheckConstraint("id = 1", name="only_one"),)

    id: Mapped[int] = mapped_column(primary_key=True, default=1, autoincrement=False)
    anchor_real: Mapped[datetime]
    anchor_business: Mapped[datetime]
    seconds_per_day: Mapped[float]
    paused: Mapped[bool]


class MailboxCursorRow(Base):
    """How far each inbox has been read."""

    __tablename__ = "mailbox_cursors"

    mailbox: Mapped[str] = mapped_column(primary_key=True)
    uid_validity: Mapped[int] = mapped_column(BigInteger)
    last_uid: Mapped[int] = mapped_column(BigInteger)


class WorkerRow(Base):
    __tablename__ = "workers"

    id: Mapped[str] = mapped_column(primary_key=True)
    seen_at: Mapped[datetime]
    state: Mapped[dict[str, Any]]
