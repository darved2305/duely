"""Real Postgres, a real local mail server and the stand-in for Groq. Nothing in the agent is replaced."""

import asyncio
import os
import subprocess
import sys
from collections.abc import AsyncIterator, Callable, Iterator
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import select, text

from followup.agent.reader import Reader
from followup.config import ROOT, Mailbox, Settings
from followup.db.clock import save_clock
from followup.db.engine import connect, sessions
from followup.db.invoices import to_domain
from followup.db.tables import Base, EmailRow, EventRow, InvoiceRow
from followup.domain.clock import IST, Clock
from followup.domain.invoice import Invoice
from followup.services.context import Context, build_context, build_reader
from followup.services.importing import import_invoices
from followup.services.inbox import receive
from tests.support.groq_stub import GroqStub, running

#: Test files can run side by side when each has its own slot, which means its own database and ports.
SLOT = int(os.environ.get("TEST_SLOT", "0"))
DATABASE = f"postgresql+asyncpg://followup@localhost:5544/followup_test{SLOT or ''}"
SMTP_PORT, AGENT_IMAP, CUSTOMER_IMAP, GROQ_PORT = (3525 + SLOT, 3143 + SLOT * 10, 3144 + SLOT * 10, 3555 + SLOT)
FIRST_DAY = datetime(2026, 12, 22, 9, 30, tzinfo=IST).astimezone(UTC)


def mailbox(address: str, imap_port: int) -> Mailbox:
    return Mailbox(
        address=address, password=SecretStr("local"), smtp_host="127.0.0.1", smtp_port=SMTP_PORT,
        imap_host="127.0.0.1", imap_port=imap_port, tls=False, sent_folder="INBOX",
    )  # fmt: skip


@pytest.fixture(scope="session")
def settings() -> Settings:
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        database_url=DATABASE,
        agent_mail=mailbox("agent@followup.local", AGENT_IMAP),
        customer_mail=mailbox("customers@followup.local", CUSTOMER_IMAP),
        allowed_recipients=["customers+*@followup.local"],
        groq_api_key=SecretStr("test"),
        groq_base_url=f"http://127.0.0.1:{GROQ_PORT}",
    )


@pytest.fixture(scope="session")
def _migrated() -> None:
    config = Config(ROOT / "backend" / "alembic.ini")
    config.set_main_option("script_location", str(ROOT / "backend" / "migrations"))
    config.attributes["url"] = DATABASE
    command.upgrade(config, "head")


@pytest.fixture
async def context(settings: Settings, _migrated: None) -> AsyncIterator[Context]:
    engine = connect(DATABASE)
    tables = ", ".join(Base.metadata.tables)
    async with engine.begin() as connection:
        await connection.execute(text(f"truncate {tables} restart identity cascade"))
    made = sessions(engine)
    async with made.begin() as session:
        await import_invoices(session, ROOT / "data" / "invoices.csv", customer_inbox=settings.customer_mail.address)
        # Paused, so each test moves time itself.
        await save_clock(session, Clock(datetime.now(UTC), FIRST_DAY, 60, paused=True))
    yield build_context(settings, made)
    await engine.dispose()


@pytest.fixture
async def groq() -> AsyncIterator[GroqStub]:
    async with running(GroqStub(), GROQ_PORT) as stub:
        yield stub


@pytest.fixture
async def reader(context: Context, settings: Settings, groq: GroqStub) -> AsyncIterator[Reader]:
    made = build_reader(settings, context.sessions)
    yield made
    await made.close()


@pytest.fixture
def mail_server() -> Iterator[None]:
    script = (
        "from tests.integration.conftest import mailbox, AGENT_IMAP, CUSTOMER_IMAP\n"
        "from followup.demo.mail_server import serve\nfrom followup.config import Settings\n"
        "serve(Settings(_env_file=None, agent_mail=mailbox('agent@followup.local', AGENT_IMAP), "
        "customer_mail=mailbox('customers@followup.local', CUSTOMER_IMAP)))"
    )
    process = subprocess.Popen([sys.executable, "-c", script], cwd=ROOT / "backend", stdout=subprocess.DEVNULL)
    yield
    process.terminate()
    process.wait(10)


class Outbox:
    """Stands in for SMTP where a test needs to see or break a single send."""

    def __init__(self) -> None:
        self.sent: list[EmailMessage] = []
        self.fail_with: list[Exception] = []

    async def send(self, message: EmailMessage) -> None:
        if self.fail_with:
            raise self.fail_with.pop(0)
        self.sent.append(message)

    async def close(self) -> None: ...


@pytest.fixture
def outbox() -> Outbox:
    return Outbox()


class World:
    """Short words for what the tests do."""

    def __init__(self, context: Context) -> None:
        self.context = context
        self._uid = 0

    async def go_to(self, day: float) -> None:
        """Stop the clock just after a day of the chase, so whatever is due that day is due."""
        async with self.context.sessions.begin() as session:
            await save_clock(
                session, Clock(datetime.now(UTC), FIRST_DAY + timedelta(days=day, minutes=5), 60, paused=True)
            )

    async def invoice(self, number: str) -> Invoice:
        async with self.context.sessions() as session:
            return to_domain(await session.get_one(InvoiceRow, number))

    async def emails(self, number: str) -> list[EmailRow]:
        async with self.context.sessions() as session:
            query = select(EmailRow).where(EmailRow.invoice_no == number).order_by(EmailRow.business_at)
            return list(await session.scalars(query))

    async def events(self, number: str) -> list[EventRow]:
        async with self.context.sessions() as session:
            query = select(EventRow).where(EventRow.invoice_no == number).order_by(EventRow.id)
            return list(await session.scalars(query))

    async def count(self, table: Any) -> int:
        async with self.context.sessions() as session:
            return len((await session.scalars(select(table))).all())

    async def get_mail(
        self, body: str, *, subject: str = "Hello", answering: str | None = None, sender: str | None = None,
        message_id: str | None = None, headers: dict[str, str] | None = None,
    ) -> None:  # fmt: skip
        self._uid += 1
        message = EmailMessage()
        message["From"] = sender or "customers@followup.local"
        message["Subject"] = subject
        message["Message-ID"] = message_id or f"<{self._uid}@customers>"
        if answering:
            message["In-Reply-To"] = answering
        for name, value in (headers or {}).items():
            message[name] = value
        message.set_content(body)
        await receive(self.context, bytes(message), mailbox="agent", uid=self._uid, uid_validity=1)


@pytest.fixture
def world(context: Context) -> World:
    return World(context)


async def until(ready: Callable[[], Any], *, seconds: float = 20) -> None:
    async with asyncio.timeout(seconds):
        while not await ready():  # noqa: ASYNC110
            await asyncio.sleep(0.05)
