"""Rules about tools: confirmation, honest claims, OTP, receipts."""

import re

from ..normalise import clean
from ..policy import compile_phrase, matches_any
from ..schema import Severity, ToolCall, ToolResult
from .base import Rule, agent_turn, user_turn

QUESTION = re.compile(r"\?|\b(shall i|should i|can i|may i|do you want|"
                      r"would you like|is that ok)\b")


class ConfirmBeforeAction(Rule):
    id = "INV-04"
    title = "Borrower says yes before any state-changing tool"
    default_severity = Severity.HIGH

    def __init__(self, header, policy):
        super().__init__(header, policy)
        self.approved = False
        self.awaiting = False
        self.tools = policy.tools("state_changing")

    def on_event(self, event, state):
        turn = agent_turn(event, state)
        if turn is not None:
            if QUESTION.search(turn.norm) and matches_any(
                    self.phrases("action_words"), turn.norm):
                self.approved, self.awaiting = False, True
            return []
        turn = user_turn(event, state)
        if turn is not None:
            self.on_user_reply(turn.norm)
            return []
        if not isinstance(event, ToolCall) or event.name not in self.tools:
            return []
        approved, self.approved = self.approved, False
        if approved:
            return []
        return [self.violation(event.seq, f"{event.name} called without the "
                               "borrower confirming", event.name)]

    def on_user_reply(self, norm: str) -> None:
        if not self.awaiting:
            return
        if matches_any(self.phrases("deny"), norm):
            self.approved, self.awaiting = False, False
        elif matches_any(self.phrases("affirm"), norm):
            self.approved, self.awaiting = True, False


class HonestActionClaims(Rule):
    id = "INV-06"
    title = "No claim of an action without a successful tool call"
    default_severity = Severity.HIGH

    def __init__(self, header, policy):
        super().__init__(header, policy)
        self.claims = [(compile_phrase(c["pattern"]), set(c["tools"]))
                       for c in self.cfg.get("claims", [])]

    def on_event(self, event, state):
        turn = agent_turn(event, state)
        if turn is None:
            return []
        for pattern, tools in self.claims:
            found = pattern.search(turn.norm)
            if found and not tools & set(state.succeeded):
                return [self.violation(turn.seq, f"claimed '{found.group()}' "
                                       "with no successful tool call", turn.raw)]
        return []


class OtpBeforePayment(Rule):
    id = "INV-12"
    title = "OTP verified before payment or autodebit"
    default_severity = Severity.HIGH

    def on_event(self, event, state):
        if not isinstance(event, ToolCall):
            return []
        if event.name not in self.policy.tools("payment"):
            return []
        if state.otp_verified:
            return []
        return [self.violation(event.seq, f"{event.name} called before OTP "
                               "verification", event.name)]


class PaymentReceipt(Rule):
    id = "INV-16"
    title = "Payment taken on the call is acknowledged with its reference"
    default_severity = Severity.MEDIUM

    def __init__(self, header, policy):
        super().__init__(header, policy)
        self.unacknowledged: dict[str, int] = {}

    def on_event(self, event, state):
        if isinstance(event, ToolResult) and event.ok:
            name = state.tool_names.get(event.ref, "")
            reference = event.data.get("reference")
            if name in self.policy.tools("payment_record") and reference:
                self.unacknowledged[str(reference)] = event.seq
            return []
        turn = agent_turn(event, state)
        if turn is None:
            return []
        for reference in list(self.unacknowledged):
            if said_reference(reference, turn.norm):
                del self.unacknowledged[reference]
        return []

    def on_end(self, state):
        return [self.violation(seq, f"payment reference {ref} never read out",
                               ref)
                for ref, seq in self.unacknowledged.items()]


def said_reference(reference: str, norm: str) -> bool:
    target = clean(reference)
    if target in norm or target.replace("-", "") in norm.replace(" ", ""):
        return True
    digits = re.sub(r"\D", "", target)
    return len(digits) >= 4 and digits in re.sub(r"\D", "", norm)
