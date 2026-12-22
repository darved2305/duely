"""The email steps: the standard ones, and any a person has changed for everyone or for one customer."""

from collections.abc import Collection
from dataclasses import asdict, replace

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from followup.db.clock import business_now
from followup.db.events import add_event
from followup.db.tables import CustomerRow, InvoiceRow, PlaybookRow
from followup.domain.decide import Rules
from followup.domain.invoice import NotAllowed, Status
from followup.domain.playbook import Playbook, Step

from .context import Context

EVERYONE = "everyone"
MOST_STEPS = 10


async def rules_for(session: AsyncSession, context: Context, slugs: Collection[str]) -> dict[str, Rules]:
    """The rules for each customer: their own steps, or everyone's, or the ones in playbook.json."""
    rows = await session.scalars(select(PlaybookRow).where(PlaybookRow.owner.in_({EVERYONE, *slugs})))
    changed = {row.owner: replace(context.rules, playbook=_read(row)) for row in rows}
    standard = changed.get(EVERYONE, context.rules)
    return {slug: changed.get(slug, standard) for slug in slugs}


async def all_playbooks(session: AsyncSession, context: Context) -> dict[str, object]:
    rows = {row.owner: row.steps for row in await session.scalars(select(PlaybookRow))}
    supplied = [asdict(step) for step in context.rules.playbook.steps]
    return {
        "everyone": rows.pop(EVERYONE, supplied),
        "supplied": supplied,
        "customers": rows,
        "reply_window": context.rules.reply_window.days,
    }


async def save_steps(context: Context, owner: str, steps: list[Step]) -> None:
    if len(steps) > MOST_STEPS:
        raise NotAllowed(f"A playbook can have at most {MOST_STEPS} emails")
    try:
        playbook = Playbook(tuple(replace(step, number=index) for index, step in enumerate(steps, start=1)))
    except ValueError as error:
        raise NotAllowed(str(error)) from error
    async with context.sessions.begin() as session:
        name = await _name_of(session, owner)
        await session.merge(PlaybookRow(owner=owner, steps=[asdict(step) for step in playbook.steps]))
        emails = (
            f"{playbook.length} email{'' if playbook.length == 1 else 's'}, the last on day {playbook.steps[-1].day}"
        )
        await _log(session, f"Email steps changed for {name}", emails)


async def reset_steps(context: Context, owner: str) -> None:
    async with context.sessions.begin() as session:
        name = await _name_of(session, owner)
        await session.execute(delete(PlaybookRow).where(PlaybookRow.owner == owner))
        await _log(session, f"Standard steps restored for {name}", "Their own steps were removed")


async def chased_with(session: AsyncSession, owner: str) -> int:
    """How many running chases a change to these steps would affect."""
    query = select(func.count()).select_from(InvoiceRow).join(CustomerRow).where(InvoiceRow.status == Status.CHASING)
    if owner == EVERYONE:
        query = query.where(CustomerRow.slug.not_in(select(PlaybookRow.owner)))
    else:
        query = query.where(CustomerRow.slug == owner)
    return await session.scalar(query) or 0


def _read(row: PlaybookRow) -> Playbook:
    return Playbook(tuple(Step(**step) for step in row.steps))


async def _name_of(session: AsyncSession, owner: str) -> str:
    if owner == EVERYONE:
        return "everyone"
    name = await session.scalar(select(CustomerRow.name).where(CustomerRow.slug == owner))
    if name is None:
        raise LookupError("There is no such customer")
    return name


async def _log(session: AsyncSession, title: str, reason: str) -> None:
    now = await business_now(session)
    add_event(session, kind="person_acted", actor="person", title=title, reason=reason, now=now)
