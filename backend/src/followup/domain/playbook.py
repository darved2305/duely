"""The follow-up sequence, as supplied in playbook.json."""

import re
from dataclasses import dataclass
from datetime import date

from .money import format_inr


@dataclass(frozen=True, slots=True)
class Step:
    number: int
    name: str
    day: int
    subject: str
    body: str

    def write(self, *, invoice_no: str, contact_name: str, amount: int, due_on: date) -> tuple[str, str]:
        """Fill in the template. Returns the subject and the body."""
        values = {
            "invoice_no": invoice_no,
            "contact_name": contact_name,
            "amount_inr": format_inr(amount).removeprefix("₹"),
            "due_date": f"{due_on.day} {due_on:%B %Y}",
        }
        return _fill(self.subject, values), _fill(self.body, values)


PLACEHOLDERS = frozenset({"invoice_no", "contact_name", "amount_inr", "due_date"})


def _fill(template: str, values: dict[str, str]) -> str:
    return re.sub(r"\{(\w+)\}", lambda found: values.get(found[1], found[0]), template)


@dataclass(frozen=True, slots=True)
class Playbook:
    steps: tuple[Step, ...]

    def __post_init__(self) -> None:
        days = [step.day for step in self.steps]
        if not days:
            raise ValueError("The playbook has no steps")
        if days != sorted(set(days)):
            raise ValueError("Each email must go out at least a day after the one before it")
        if days[0] != 0:
            raise ValueError("The first email goes out on the start day")
        for step in self.steps:
            if not step.name.strip() or not step.subject.strip() or not step.body.strip():
                raise ValueError("Every email needs a name, a subject and some text")
            unknown = set(re.findall(r"\{(\w+)\}", step.subject + step.body)) - PLACEHOLDERS
            if unknown:
                raise ValueError(f"“{step.name}” uses {{{sorted(unknown)[0]}}}, which the agent cannot fill in")

    def step(self, number: int) -> Step:
        return self.steps[number - 1]

    @property
    def length(self) -> int:
        return len(self.steps)
