"""What the model is asked to return, and nothing else.

The model reports what the customer said. It has no tools, sees one customer at a time and cannot name an
action, so the worst a malicious email can do is be misread, and the checks and the rules both sit behind it.
"""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from followup.domain.invoice import ClaimKind


class Topic(StrEnum):
    """What "anything else" was about."""

    ACKNOWLEDGED = "acknowledged"
    AUTOMATIC_REPLY = "automatic_reply"
    WILL_PAY_NO_DATE = "will_pay_no_date"
    WANTS_MORE_TIME = "wants_more_time"
    WANTS_DOCUMENT = "wants_document"
    NEW_CONTACT = "new_contact"
    STOP_EMAILING = "stop_emailing"
    QUESTION = "question"
    UNRELATED = "unrelated"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PromisedPayment(_Strict):
    due_on: str | None = Field(description="YYYY-MM-DD, worked out from the date the email was received")
    due_words: str = Field(description="The exact words in the email that give the date, or an empty string")
    amount: int | None = Field(description="Rupees. null means the full balance, or whatever is left")


class Statement(_Strict):
    invoices: list[str] = Field(description="Invoice numbers from the open invoices this statement is about")
    kind: ClaimKind
    summary: str = Field(description="One plain sentence for a busy colleague, under 15 words")
    quote: str = Field(description="The part of the email that proves this, copied exactly")
    promised: list[PromisedPayment] = Field(description="Only for kind promise. One entry for each payment")
    depends_on: str | None = Field(description="What must happen before they pay, if they said so")
    paid_amount: int | None = Field(description="Only for kind paid, and only if the email states an amount")
    payment_reference: str | None = Field(description="Only for kind paid. The UTR, cheque or transaction number")
    topic: Topic | None = Field(description="Only for kind other")
    new_contact: str | None = Field(description="A new email address, phone number or person to contact")


class Reading(_Strict):
    statements: list[Statement]


def json_schema() -> dict[str, Any]:
    return strict_schema(Reading)


def strict_schema(model: type[BaseModel]) -> dict[str, Any]:
    """The strict form Groq needs: no $refs, everything required, nothing extra."""
    schema = model.model_json_schema()
    definitions = schema.pop("$defs", {})

    def tidy(node: Any) -> Any:
        if isinstance(node, list):
            return [tidy(item) for item in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            target = tidy(definitions[node["$ref"].rsplit("/", 1)[-1]])
            return {**target, **{key: value for key, value in node.items() if key == "description"}}
        kept = {key: tidy(value) for key, value in node.items() if key not in {"title", "default"}}
        if kept.get("type") == "object":
            kept["required"] = list(kept["properties"])
            kept["additionalProperties"] = False
        return kept

    tidied: dict[str, Any] = tidy(schema)
    return tidied
