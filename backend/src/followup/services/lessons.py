"""What people have taught the agent. Notes go to the reader, and names go to the bank matcher."""

from collections.abc import Collection

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from followup.db.clock import business_now
from followup.db.events import CHANGED, add_event, notify
from followup.db.tables import CustomerRow, LessonRow
from followup.domain.invoice import NotAllowed

from .context import Context

READING, NAME = "reading", "name"
#: Enough to help, few enough that the email itself stays the main thing.
MOST_NOTES = 6


async def notes_for(session: AsyncSession, customer_id: int | None) -> list[LessonRow]:
    query = (
        select(LessonRow)
        .where(LessonRow.kind == READING, or_(LessonRow.customer_id == customer_id, LessonRow.customer_id.is_(None)))
        # Notes about this customer come before general ones, and new ones before old.
        .order_by(LessonRow.customer_id.is_(None), LessonRow.id.desc())
        .limit(MOST_NOTES)
    )
    return list(await session.scalars(query))


async def mark_used(session: AsyncSession, ids: Collection[int]) -> None:
    if ids:
        await session.execute(
            update(LessonRow).where(LessonRow.id.in_(ids)).values(times_used=LessonRow.times_used + 1)
        )


async def teach(
    session: AsyncSession, *, kind: str, text: str, source: str, customer: CustomerRow | None, alias: str | None = None
) -> None:
    same = await session.scalar(
        select(LessonRow.id).where(
            LessonRow.kind == kind,
            LessonRow.text == text,
            LessonRow.customer_id == customer.id if customer else LessonRow.customer_id.is_(None),
        )
    )
    if same:
        return
    session.add(
        LessonRow(kind=kind, text=text, source=source, customer_id=customer.id if customer else None, alias=alias)
    )
    now = await business_now(session)
    add_event(
        session, kind="person_acted", actor="person", title="Taught the agent", reason=text, now=now,
        customer_id=customer.id if customer else None,
    )  # fmt: skip


async def teach_by_hand(
    context: Context, *, kind: str, text: str, customer_slug: str | None, alias: str | None
) -> None:
    async with context.sessions.begin() as session:
        customer = None
        if customer_slug:
            customer = await session.scalar(select(CustomerRow).where(CustomerRow.slug == customer_slug))
            if customer is None:
                raise LookupError("There is no such customer")
        if kind == NAME:
            if customer is None or not alias:
                raise NotAllowed("Choose the customer, and write the name as the bank shows it")
            text = f"“{alias.upper()}” on the bank statement is {customer.name}"
        await teach(session, kind=kind, text=text, source="You told it", customer=customer, alias=alias)


async def change_lesson(context: Context, lesson_id: int, text: str) -> None:
    async with context.sessions.begin() as session:
        lesson = await _get(session, lesson_id)
        if lesson.kind == NAME:
            raise NotAllowed("Forget this one and add the right name instead")
        lesson.text = text
        await _log(session, "Changed what the agent knows", text, lesson.customer_id)


async def forget_lesson(context: Context, lesson_id: int) -> None:
    async with context.sessions.begin() as session:
        lesson = await _get(session, lesson_id)
        await session.delete(lesson)
        await _log(session, "Made the agent forget", lesson.text, lesson.customer_id)


async def _get(session: AsyncSession, lesson_id: int) -> LessonRow:
    lesson = await session.get(LessonRow, lesson_id, with_for_update=True)
    if lesson is None:
        raise LookupError("The agent has already forgotten this")
    return lesson


async def _log(session: AsyncSession, title: str, reason: str, customer_id: int | None) -> None:
    now = await business_now(session)
    add_event(
        session, kind="person_acted", actor="person", title=title, reason=reason, now=now, customer_id=customer_id
    )
    notify(session, CHANGED)
