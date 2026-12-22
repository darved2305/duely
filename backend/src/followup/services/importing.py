"""Loads invoices.csv. Running it twice changes nothing."""

import csv
import re
from datetime import date
from pathlib import Path

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from followup.db.tables import BankPaymentRow, CustomerRow, InvoiceRow
from followup.domain.invoice import Status
from followup.mail.matching import without_tag


def slug_of(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def test_address(inbox: str, name: str) -> str:
    """you@gmail.com becomes you+sharma-traders@gmail.com, so one test inbox can play every customer."""
    user, _, domain = without_tag(inbox).partition("@")
    return f"{user}+{slug_of(name)}@{domain}".lower()


async def import_payments(session: AsyncSession, path: Path) -> int:
    """Loads the bank statement. Payments already decided are left alone."""
    with path.open(newline="") as file:
        rows = [
            {
                "id": row["id"],
                "received_on": date.fromisoformat(row["received_on"]),
                "amount": int(row["amount_inr"]),
                "reference": row["reference"],
                "narration": row["narration"],
                "status": "open",
                "version": 1,
            }
            for row in csv.DictReader(file)
        ]
    result = await session.execute(
        insert(BankPaymentRow).values(rows).on_conflict_do_nothing().returning(BankPaymentRow.id)
    )
    return len(result.all())


async def import_invoices(session: AsyncSession, path: Path, *, customer_inbox: str) -> tuple[int, int]:
    """Returns the number of customers, and how many invoices are new."""
    with path.open(newline="") as file:
        rows = list(csv.DictReader(file))

    customers: dict[str, int] = {}
    added = 0
    for row in {row["customer"]: row for row in rows}.values():
        name = row["customer"]
        email = test_address(customer_inbox, name)
        values = {
            "name": name,
            "slug": slug_of(name),
            "contact_name": row["contact_name"],
            "email": email,
            "listed_email": row["contact_email"],
        }
        statement = insert(CustomerRow).values(**values)
        result = await session.execute(
            statement.on_conflict_do_update(index_elements=["name"], set_={"email": email}).returning(CustomerRow.id)
        )
        customers[name] = result.scalar_one()
    for row in rows:
        result = await session.execute(
            insert(InvoiceRow)
            .values(
                number=row["invoice_no"],
                customer_id=customers[row["customer"]],
                invoiced_on=date.fromisoformat(row["invoice_date"]),
                due_on=date.fromisoformat(row["due_date"]),
                amount=int(row["amount_inr"]),
                received=0, credited=0, cycle=0, steps_sent=0, vague_replies=0, version=1,
                status=Status.NOT_STARTED, reason="Not started yet", promise=[],
            )
            .on_conflict_do_nothing()
            .returning(InvoiceRow.number)
        )  # fmt: skip
        added += result.scalar_one_or_none() is not None
    return len(customers), added
