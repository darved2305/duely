"""Whole rupees. Amounts are integers everywhere, so nothing is ever rounded."""

import re
from collections.abc import Iterable, Mapping
from itertools import combinations

LARGEST_SEARCH = 12


def format_inr(amount: int) -> str:
    """₹1,67,610, with Indian digit grouping."""
    digits = str(abs(amount))
    head, tail = digits[:-3], digits[-3:]
    if head:
        tail = re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", head) + "," + tail
    return f"{'-' if amount < 0 else ''}₹{tail}"


def regroup(text: str) -> str:
    """Write every rupee amount in a sentence the Indian way: ₹200,000 becomes ₹2,00,000."""
    return re.sub(
        r"(?:₹|\bRs\.?)\s?(\d[\d,]*\d|\d)(?![\d.]*\d)", lambda found: format_inr(int(found[1].replace(",", ""))), text
    )


def join_words(items: Iterable[str]) -> str:
    """a, b and c"""
    words = list(items)
    return "".join(words) if len(words) < 2 else f"{', '.join(words[:-1])} and {words[-1]}"


def invoices_paid_by(total: int, balances: Mapping[str, int]) -> tuple[str, ...] | None:
    """The invoices a lump sum settles exactly, if there is only one way to make that sum.

    Two possible answers are as bad as none, because picking one would be a guess.
    """
    names = sorted(balances)
    if len(names) > LARGEST_SEARCH:
        return None
    found: list[tuple[str, ...]] = [
        group
        for size in range(1, len(names) + 1)
        for group in combinations(names, size)
        if sum(balances[name] for name in group) == total
    ]
    return found[0] if len(found) == 1 else None
