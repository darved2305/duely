"""Which actions make sense for an invoice. The page asks for this list, so the rules live in one place."""

from enum import StrEnum

from .invoice import FINISHED, Status


class Action(StrEnum):
    START = "start"
    CONFIRM_PAYMENT = "confirm_payment"
    NOT_RECEIVED = "not_received"
    RESOLVE_DISPUTE = "resolve_dispute"
    RESUME = "resume"
    RECORD_PROMISE = "record_promise"
    MARK_DISPUTED = "mark_disputed"
    STOP = "stop"
    CLOSE = "close"


#: The first action is the one a person most likely wants.
_BY_STATUS: dict[Status, tuple[Action, ...]] = {
    Status.NOT_STARTED: (Action.START, Action.CONFIRM_PAYMENT, Action.CLOSE),
    Status.CHASING: (Action.CONFIRM_PAYMENT, Action.RECORD_PROMISE, Action.MARK_DISPUTED, Action.STOP, Action.CLOSE),
    Status.PROMISED: (Action.CONFIRM_PAYMENT, Action.RECORD_PROMISE, Action.MARK_DISPUTED, Action.CLOSE),
    Status.PROMISE_MISSED: (Action.RESUME, Action.CONFIRM_PAYMENT, Action.RECORD_PROMISE, Action.CLOSE),
    Status.DISPUTED: (Action.RESOLVE_DISPUTE, Action.CONFIRM_PAYMENT, Action.CLOSE),
    Status.CONFIRMING: (Action.CONFIRM_PAYMENT, Action.NOT_RECEIVED, Action.CLOSE),
    Status.NO_REPLY: (Action.RESUME, Action.CONFIRM_PAYMENT, Action.RECORD_PROMISE, Action.CLOSE),
    Status.OPTED_OUT: (Action.RESUME, Action.CONFIRM_PAYMENT, Action.RECORD_PROMISE, Action.CLOSE),
    Status.UNSURE: (Action.RECORD_PROMISE, Action.CONFIRM_PAYMENT, Action.MARK_DISPUTED, Action.RESUME, Action.CLOSE),
}


def actions_for(status: Status) -> tuple[Action, ...]:
    return () if status in FINISHED else _BY_STATUS[status]
