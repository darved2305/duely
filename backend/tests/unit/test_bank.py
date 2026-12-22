"""Matching bank payments, with the lines from the sample bank statement."""

import csv
from datetime import date

import pytest

from followup.config import ROOT
from followup.domain.bank import BankLine, Debtor, Strength, Suggestion, sender_of, suggest


def _debtors(**changes: dict[str, object]) -> list[Debtor]:
    owed: dict[str, dict[str, int]] = {}
    with (ROOT / "data" / "invoices.csv").open(newline="") as file:
        for row in csv.DictReader(file):
            owed.setdefault(row["customer"], {})[row["invoice_no"]] = int(row["amount_inr"])
    made = []
    for index, (name, balances) in enumerate(owed.items(), start=1):
        details: dict[str, object] = {
            "balances": balances, "claimed": {}, "promised": {}, "mentioned": frozenset(), "references": frozenset(),
        }  # fmt: skip
        details |= changes.get(name.split()[0].lower(), {})
        made.append(Debtor(id=index, name=name, **details))  # type: ignore[arg-type]
    return made


def _line(payment_id: str) -> BankLine:
    with (ROOT / "data" / "bank_payments.csv").open(newline="") as file:
        row = next(row for row in csv.DictReader(file) if row["id"] == payment_id)
    received = date.fromisoformat(row["received_on"])
    return BankLine(row["id"], received, int(row["amount_inr"]), row["reference"], row["narration"])


def split(found: Suggestion) -> list[tuple[str, int, int]]:
    return [(item.invoice, item.amount, item.credit) for item in found.allocations]


@pytest.mark.parametrize(
    ("payment", "strength", "expected"),
    [
        ("P01", "certain", [("INV-101", 75_090, 0), ("INV-102", 99_040, 0)]),
        ("P02", "unknown", []),
        ("P03", "not_customer", []),
        ("P04", "likely", [("INV-120", 379_700, 0)]),
        ("P05", "likely", [("INV-112", 90_960, 0)]),
        ("P07", "certain", [("INV-119", 40_670, 830)]),
        ("P12", "certain", [("INV-133", 35_950, 0), ("INV-134", 131_660, 0)]),
        ("P14", "likely", [("INV-108", 50_000, 0)]),
        ("P16", "certain", [("INV-104", 130_280, 0)]),
    ],
)
def test_the_sample_bank_lines(payment: str, strength: str, expected: list[tuple[str, int, int]]) -> None:
    found = suggest(_line(payment), _debtors())
    assert (found.strength, split(found)) == (Strength(strength), expected)
    assert found.clues


@pytest.mark.parametrize(
    ("payment", "customer", "knows", "expected"),
    [
        ("P08", "deccan", {"promised": {"INV-107": (20_000,)}}, [("INV-107", 20_000, 0)]),
        ("P09", "nilgiri", {"claimed": {"INV-121": 200_000}}, [("INV-121", 200_000, 0)]),
        ("P10", "bharat", {"mentioned": frozenset({35_000})}, [("INV-135", 385_180, 35_000)]),
        ("P15", "highway", {"promised": {"INV-143": (50_000,)}}, [("INV-143", 50_000, 0)]),
    ],
)
def test_what_customers_wrote_explains_the_rest(
    payment: str, customer: str, knows: dict[str, object], expected: list[tuple[str, int, int]]
) -> None:
    assert suggest(_line(payment), _debtors()).strength is Strength.LIKELY
    found = suggest(_line(payment), _debtors(**{customer: knows}))
    assert (found.strength, split(found)) == (Strength.CERTAIN, expected)


def test_a_name_someone_taught_the_agent_is_enough() -> None:
    found = suggest(_line("P05"), _debtors(coastal={"aliases": ("CCC LOGISTICS",)}))
    assert found.strength is Strength.CERTAIN
    assert "You taught me" in found.clues[0].text


def test_a_reference_the_customer_gave_beats_the_name() -> None:
    line = BankLine("X", date(2026, 12, 9), 51_140, "ICICR52026120998812", "NEFT CR-SOMEONE ELSE")
    found = suggest(line, _debtors(rajdhani={"references": frozenset({"ICICR52026120998812"})}))
    assert split(found) == [("INV-128", 51_140, 0)]


def test_an_amount_that_fits_two_customers_is_nobodys() -> None:
    line = BankLine("X", date(2026, 12, 9), 500, "", "CHQ DEP 1")
    twins = [Debtor(n, f"Firm {n}", {f"INV-{n}": 500}, {}, {}, frozenset(), frozenset()) for n in (1, 2)]
    assert suggest(line, twins).strength is Strength.UNKNOWN


def test_the_name_is_found_among_the_codes() -> None:
    assert sender_of("NEFT CR-HDFCN52026122104471-PATEL PACKAG") == "PATEL PACKAG"
    assert sender_of("RTGS CR-GANGA FERT LTD") == "GANGA FERT"
    assert sender_of("CHQ DEP 004512 CLG") == ""
