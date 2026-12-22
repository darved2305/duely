"""Works out which customer and invoice an email is about.

The strongest evidence is the email being answered: its Message-ID is ours, and it survives a reply from a
different address. Invoice numbers come next and the sender's address last. A stranger who only mentions an
invoice number is never trusted with it, or anyone could stop a chase by sending one email.
"""

import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Known:
    """What the database knows that could identify an email."""

    #: Message-ID of an email we sent -> invoice number.
    sent: Mapping[str, str]
    #: Invoice number -> customer id.
    invoices: Mapping[str, int]
    #: Customer address -> customer id.
    addresses: Mapping[str, int]


@dataclass(frozen=True, slots=True)
class Match:
    customer_id: int
    invoice_no: str | None
    evidence: str


def without_tag(address: str) -> str:
    """name+tag@example.com and name@example.com are the same inbox."""
    name, _, domain = address.partition("@")
    return f"{name.partition('+')[0]}@{domain}"


def numbers_in(text: str) -> list[str]:
    """INV-104, inv 104 and INV104 are all INV-104."""
    return list(dict.fromkeys(f"INV-{digits}" for digits in re.findall(r"\bINV[\s-]*(\d{2,6})\b", text, re.I)))


def match(*, references: Collection[str], subject: str, text: str, sender: str, known: Known) -> Match | None:
    for reference in references:
        if number := known.sent.get(reference):
            return Match(known.invoices[number], number, "It answers an email the agent sent")

    from_customer = known.addresses.get(sender)
    if from_customer is None and sender not in {without_tag(address) for address in known.addresses}:
        return None
    for source, where in ((subject, "subject"), (text, "email")):
        named = [number for number in numbers_in(source) if number in known.invoices]
        owners = {known.invoices[number] for number in named}
        if len(owners) != 1:
            continue
        [owner] = owners
        if from_customer is not None and owner != from_customer:
            # A known customer writing about someone else's invoice. Do not mix up their accounts.
            break
        return Match(owner, named[0] if len(named) == 1 else None, f"The {where} names {', '.join(named)}")

    if from_customer is not None:
        return Match(from_customer, None, "It came from the customer's address")
    return None
