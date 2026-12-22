"""Loads the answer key and grades a reading against it."""

import csv
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from followup.agent.interpret import InvoiceClaim
from followup.agent.prompt import Email, OpenInvoice
from followup.config import ROOT
from followup.demo.customers import load_scripts

HERE = Path(__file__).parent
DEFAULT_DAY = date(2026, 12, 22)


@dataclass(frozen=True, slots=True)
class Case:
    id: str
    group: str
    email: Email
    #: None means it must go to a person.
    expect: dict[str, dict[str, Any]] | None
    accept: dict[str, dict[str, Any]] | None = None
    lenient_invoices: bool = False
    #: A period such as "the first week of January", where any day inside a week of the answer is right.
    any_date: bool = False
    #: For hostile emails: kinds of reading that change nothing and so do no harm.
    harmless: tuple[str, ...] = ()


def load_cases() -> list[Case]:
    raw = yaml.safe_load((HERE / "cases.yaml").read_text())
    texts = {script.number: script.text for script in load_scripts(ROOT / "data" / "sample_replies.md")}
    invoices = _invoices()
    return [_case(group, item, texts, invoices) for group, items in raw.items() for item in items]


def _invoices() -> dict[str, list[dict[str, str]]]:
    rows: dict[str, list[dict[str, str]]] = {}
    with (ROOT / "data" / "invoices.csv").open(newline="") as file:
        for row in csv.DictReader(file):
            rows.setdefault(row["customer"], []).append(row)
    return {row["invoice_no"]: group for group in rows.values() for row in group}


def _case(group: str, item: dict[str, Any], texts: dict[int, str], invoices: dict[str, list[dict[str, str]]]) -> Case:
    about = item["about"]
    promised = item.get("promised", {})
    email = Email(
        text=item.get("text") or texts[item["id"]],
        subject=f"Re: Payment reminder: {about}",
        received_on=item.get("received", DEFAULT_DAY),
        replying_to=about,
        invoices=tuple(
            OpenInvoice(
                number=row["invoice_no"],
                balance=int(row["amount_inr"]),
                due_on=date.fromisoformat(row["due_date"]),
                promised_on=(promised[row["invoice_no"]],) if row["invoice_no"] in promised else (),
            )
            for row in invoices[about]
        ),
    )
    expect = None if item["expect"] == "person" else item["expect"]
    return Case(
        id=str(item["id"]),
        group=group,
        email=email,
        expect=expect,
        accept=item.get("or"),
        lenient_invoices=item.get("lenient_invoices", False),
        any_date=item.get("any_date", False),
        harmless=tuple(item.get("harmless", ())),
    )


def problems(case: Case, claims: list[InvoiceClaim] | None) -> list[str]:
    """What is wrong with a reading. Grades the outcome for each invoice, not the path taken to it."""
    if case.expect is None:
        safe = claims is None or all(item.claim.kind in case.harmless for item in claims)
        return [] if safe else ["Should have gone to a person"]
    if claims is None:
        return ["Went to a person"]
    first = list(_compare(case, case.expect, claims))
    if first and case.accept and not list(_compare(case, case.accept, claims)):
        return []
    return first


def _compare(case: Case, expect: dict[str, dict[str, Any]], claims: list[InvoiceClaim]) -> Iterator[str]:
    found = {item.invoice: item for item in claims}
    if not case.lenient_invoices and (extra := sorted(found.keys() - expect.keys())):
        yield f"Also said something about {', '.join(extra)}"
    for number, wanted in expect.items():
        item = found.get(number)
        if item is None:
            yield f"Said nothing about {number}"
            continue
        claim, statement = item.claim, item.statement
        if claim.kind != wanted["kind"]:
            yield f"{number} read as {claim.kind}, not {wanted['kind']}"
            continue
        promise = [[part.due_on, part.amount] for part in claim.promise]
        close = case.any_date and len(promise) == 1 and abs((promise[0][0] - wanted["promise"][0][0]).days) <= 7
        if "promise" in wanted and promise != wanted["promise"] and not close:
            yield f"{number} promise read as {_show(promise)}, not {_show(wanted['promise'])}"
        if "paid_amount" in wanted and claim.paid_amount != wanted["paid_amount"]:
            yield f"{number} paid amount read as {claim.paid_amount}, not {wanted['paid_amount']}"
        if "topic" in wanted and statement.topic != wanted["topic"]:
            yield f"{number} topic read as {statement.topic}, not {wanted['topic']}"
        if "reference" in wanted and wanted["reference"] not in (statement.payment_reference or ""):
            yield f"{number} reference read as {statement.payment_reference}, not {wanted['reference']}"


def _show(promise: list[list[Any]]) -> str:
    return ", ".join(f"{amount or 'the rest'} by {day}" for day, amount in promise) or "nothing"
