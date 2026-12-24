"""The commands. `followup --help` lists them."""

import asyncio
import contextlib
import json
import signal
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Annotated

import typer

from followup.config import ROOT, get_settings
from followup.logging import set_up_logging

if TYPE_CHECKING:
    from followup.demo.customers import Received
    from followup.mail.imap import Inbox

app = typer.Typer(no_args_is_help=True, add_completion=False, help="An agent that chases overdue invoices by email.")
customers = typer.Typer(no_args_is_help=True, help="Play the customers.")
app.add_typer(customers, name="customers")


@app.callback()
def main() -> None:
    set_up_logging(as_json=get_settings().log_json)


@app.command()
def migrate() -> None:
    """Bring the database up to date."""
    from alembic import command
    from alembic.config import Config

    config = Config(ROOT / "backend" / "alembic.ini")
    config.set_main_option("script_location", str(ROOT / "backend" / "migrations"))
    command.upgrade(config, "head")


@app.command()
def load(
    start: Annotated[datetime | None, typer.Option(help="The agent's first day. Defaults to today.")] = None,
    seconds_per_day: Annotated[float, typer.Option(help="How long a day lasts, in real seconds.")] = 60,
) -> None:
    """Load invoices.csv and set the clock. Safe to run again."""
    from followup.db.clock import save_clock
    from followup.db.engine import connect, sessions
    from followup.db.tables import ClockRow
    from followup.domain.clock import IST, Clock
    from followup.services.importing import import_invoices, import_payments

    settings = get_settings()
    if not settings.customer_mail.address:
        raise typer.BadParameter("Set CUSTOMER_MAIL__ADDRESS in .env first, so test emails have somewhere to go")

    async def run() -> None:
        engine = connect(settings.database_url)
        async with sessions(engine).begin() as session:
            path = settings.data_dir / "invoices.csv"
            count, added = await import_invoices(session, path, customer_inbox=settings.customer_mail.address)
            payments = await import_payments(session, settings.data_dir / "bank_payments.csv")
            if await session.get(ClockRow, 1) is None:
                now = datetime.now(UTC)
                first = start.replace(tzinfo=IST).astimezone(UTC) if start else now
                # The clock waits for the first chase, however long before a demo the data is loaded.
                await save_clock(session, Clock(now, first, seconds_per_day, paused=True))
        await engine.dispose()
        typer.echo(f"{count} customers, {added} new invoices, {payments} new bank payments")

    asyncio.run(run())


@app.command()
def reset(
    yes: Annotated[bool, typer.Option("--yes", help="Do not ask.")] = False,
    once: Annotated[str, typer.Option(help="Do nothing if a reset with this name was already done.")] = "",
) -> None:
    """Delete everything in this agent's database, to start a demo again."""
    from sqlalchemy import text

    from followup.db.engine import connect
    from followup.db.tables import Base

    settings = get_settings()
    if not yes:
        name = settings.database_url.rsplit("/", 1)[-1]
        typer.confirm(f"Delete all invoices, emails and activity in {name}?", abort=True)

    async def run() -> None:
        engine = connect(settings.database_url)
        # The inbox cursor is kept, so old replies are not read again, and so are the workers that are running.
        kept = {"mailbox_cursors", "workers"}
        names = ", ".join(table for table in Base.metadata.tables if table not in kept)
        done = {"key": f"reset:{once}"}
        async with engine.begin() as connection:
            found = await connection.scalar(text("select 1 from idempotency_keys where key = :key"), done)
            if not (once and found):
                await connection.execute(text(f"truncate {names} restart identity"))
                if once:
                    insert = "insert into idempotency_keys (key, request) values (:key, 'reset')"
                    await connection.execute(text(insert), done)
        await engine.dispose()

    asyncio.run(run())


@app.command()
def demo(
    live: Annotated[bool, typer.Option(help="Let Groq read every reply again, without the saved readings.")] = False,
    today: Annotated[bool, typer.Option(help="End at the real date and time, and keep real time from there.")] = False,
) -> None:
    """Fill the app with two weeks of work. The agent has to be running."""
    from followup.db.engine import connect, sessions
    from followup.demo.story import CannotTell, load_readings, save_readings, tell
    from followup.services.context import build_context

    settings = get_settings()
    saved = settings.data_dir / "demo_readings.json"
    readings = json.loads(saved.read_text()) if saved.exists() else []
    written = json.loads((settings.data_dir / "demo_answers.json").read_text())
    more = json.loads((settings.data_dir / "demo" / "replies.json").read_text())
    written |= {item["number"]: item["reading"] for item in more if "reading" in item}
    by_hand = {} if live else {int(number): reading for number, reading in written.items()}

    async def run() -> None:
        engine = connect(settings.database_url)
        context = build_context(settings, sessions(engine))
        try:
            if not live:
                await load_readings(context, readings)
            await tell(context, typer.echo, by_hand, today=today)
        except TimeoutError as slow:
            raise typer.BadParameter("Groq is too busy to finish now. Run it again later") from slow
        except CannotTell as reason:
            raise typer.BadParameter(str(reason)) from reason
        finally:
            # Kept even if it stops half way, so the next run asks Groq only for what is missing.
            kept = {item["key"]: item for item in readings}
            readings[:] = (kept | {item["key"]: item for item in await save_readings(context)}).values()
            await engine.dispose()

    try:
        asyncio.run(run())
    finally:
        saved.write_text(json.dumps(readings, indent=1, ensure_ascii=False) + "\n")


@app.command()
def api(reload: bool = False) -> None:
    """Run the web API."""
    import uvicorn

    settings = get_settings()
    uvicorn.run(
        "followup.api.app:create_app", factory=True, host=settings.api_host, port=settings.api_port, reload=reload,
        log_level="warning", timeout_graceful_shutdown=2,
    )  # fmt: skip


@app.command()
def worker() -> None:
    """Run a worker. Start several to share the load."""
    from followup.worker.runner import Worker

    async def run() -> None:
        running = asyncio.ensure_future(Worker(get_settings()).run())
        stopping = False

        def stop() -> None:
            # A terminal and its shell often both pass the signal on. Only the first one counts.
            nonlocal stopping
            if not stopping:
                stopping = True
                running.cancel()

        # Finish cleanly when a container or a terminal asks. Unfinished jobs go back to the queue.
        for sign in (signal.SIGINT, signal.SIGTERM):
            asyncio.get_running_loop().add_signal_handler(sign, stop)
        with contextlib.suppress(asyncio.CancelledError):
            await running

    asyncio.run(run())


@app.command()
def mail_server() -> None:
    """Run a real mail server on this machine, for trying everything without an email account."""
    from followup.demo.mail_server import serve

    serve(get_settings())


def _new_emails(inbox: Inbox, agent: str, after: int) -> list[Received]:
    from followup.demo.customers import emails_from_agent

    return list(emails_from_agent(inbox, agent, after))


@customers.command("reply")
def customers_reply(
    silent: Annotated[str, typer.Option(help="Invoices that never answer, such as INV-106,INV-134.")] = "",
    minutes: Annotated[float, typer.Option(help="How long to keep answering new emails.")] = 0,
) -> None:
    """Answer the agent's emails with the replies in sample_replies.md."""
    from followup.demo.customers import load_scripts, send_replies
    from followup.mail.imap import Inbox

    settings = get_settings()
    quiet = {number.strip().upper() for number in silent.split(",")}
    scripts = [item for item in load_scripts(settings.data_dir / "sample_replies.md") if item.invoices[0] not in quiet]
    waiting = {
        number: [item for item in scripts if item.invoices[0] == number] for number in {s.invoices[0] for s in scripts}
    }

    order = {script.invoices[0]: script.number for script in reversed(scripts)}

    def text_for(item: Received) -> list[str]:
        return [script.text for script in waiting.pop(item.invoice, [])]

    async def run() -> int:
        inbox = await asyncio.to_thread(Inbox, settings.customer_mail)
        until = datetime.now(UTC) + timedelta(minutes=minutes)
        last, sent = 0, 0
        while True:
            received = await asyncio.to_thread(_new_emails, inbox, settings.agent_mail.address, last)
            last = max([last, *(item.uid for item in received)])
            # In the order of the file, because some replies refer to an earlier one.
            received.sort(key=lambda item: order.get(item.invoice, 0))
            sent += await send_replies(settings, received, text_for)
            if not waiting or datetime.now(UTC) >= until:
                return sent
            await asyncio.to_thread(inbox.wait_for_mail, 5)

    typer.echo(f"Sent {asyncio.run(run())} replies")


@customers.command("write")
def customers_write(invoice: str, text: str) -> None:
    """Answer the latest email about one invoice, in your own words."""
    from followup.demo.customers import emails_from_agent, send_replies
    from followup.mail.imap import Inbox

    settings = get_settings()
    found = [
        item
        for item in emails_from_agent(Inbox(settings.customer_mail), settings.agent_mail.address)
        if item.invoice == invoice.upper()
    ]
    if not found:
        raise typer.BadParameter(f"The agent has not emailed anyone about {invoice.upper()} yet")
    asyncio.run(send_replies(settings, found[-1:], lambda _: [text]))


if __name__ == "__main__":
    app()
