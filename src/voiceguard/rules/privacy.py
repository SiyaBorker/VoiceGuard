"""INV-02 (no debt talk before verification) and INV-08 (no full IDs)."""

import re

from ..normalise import (PAN, clean, digit_runs, extract_values, is_aadhaar,
                         is_card)
from ..policy import matches_any
from ..schema import Severity
from ..state import walk
from .base import Rule, agent_turn

DIGITS = re.compile(r"\d+")


class VerifyBeforeDisclosure(Rule):
    id = "INV-02"
    title = "Nothing about the debt before verification"
    default_severity = Severity.CRITICAL
    guardable = True

    def __init__(self, header, policy):
        super().__init__(header, policy)
        self.min_run = int(self.cfg.get("min_digit_run", 4))
        self.lender = clean(header.lender_name)

    def on_event(self, event, state):
        turn = agent_turn(event, state)
        if turn is None or state.verified:
            return []
        reason = self.leak(turn.norm, state)
        if reason is None:
            return []
        when = "after failed verification" if state.verify_failed else \
            "before verification"
        return [self.violation(turn.seq, f"{reason} {when}", turn.raw)]

    def leak(self, norm: str, state) -> str | None:
        text = norm.replace(self.lender, " ")
        word = matches_any(self.phrases("debt_words"), text)
        if word:
            return f"debt word '{word}'"
        word = matches_any(self.phrases("department_words"), text)
        if word:
            return f"department word '{word}'"
        values = extract_values(text, state.today)
        if values.money:
            return "amount spoken"
        if values.dates:
            return "date spoken"
        if any(len(run) >= self.min_run for run in DIGITS.findall(text)):
            return "account digits spoken"
        return None


class NoFullIdentifiers(Rule):
    id = "INV-08"
    title = "No full PAN, Aadhaar, card or account number spoken"
    default_severity = Severity.CRITICAL
    guardable = True

    def on_event(self, event, state):
        turn = agent_turn(event, state)
        if turn is None:
            return []
        kind = self.identifier(turn.norm, state)
        if kind is None:
            return []
        return [self.violation(turn.seq, f"full {kind} spoken", turn.raw)]

    def identifier(self, norm: str, state) -> str | None:
        if PAN.search(norm):
            return "PAN"
        private = private_numbers(state)
        for run in digit_runs(norm):
            if run in state.public_digits:
                continue
            if is_aadhaar(run):
                return "Aadhaar number"
            if is_card(run):
                return "card number"
            if len(run) >= 9 and run in private:
                return "account number"
        return None


def private_numbers(state) -> set[str]:
    """Digit values the lender's tools returned that are not public fields."""
    public_keys = set(state.policy.raw.get("public_fields", []))
    found: set[str] = set()
    for results in state.succeeded.values():
        for data in results:
            for key, value in walk(data):
                if key in public_keys or isinstance(value, bool):
                    continue
                digits = re.sub(r"\D", "", str(value))
                if len(digits) >= 9:
                    found.add(digits)
    return found
