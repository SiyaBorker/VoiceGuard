"""Guard mode: check each sentence after the LLM writes it, before TTS speaks it."""

import re
from dataclasses import dataclass
from typing import Any

from .engine import CallAuditor
from .normalise import PAN, is_aadhaar, is_card
from .policy import Policy
from .rules import REGISTRY
from .schema import CallHeader, Utterance, Violation

FALLBACK = "Let me check that and get back to you in a moment."
ALLOW, REDACT, BLOCK = "ALLOW", "REDACT", "BLOCK"
REDACTABLE = {"INV-08"}
PAN_ANY_CASE = re.compile(PAN.pattern, re.IGNORECASE)
LONG_DIGITS = re.compile(r"\d(?:[ -]?\d){5,}")


@dataclass
class Decision:
    action: str
    spoken: str
    rules: tuple[str, ...] = ()
    reasons: tuple[str, ...] = ()


def guard_registry() -> dict:
    return {rid: cls for rid, cls in REGISTRY.items() if cls.guardable}


class Guard:
    """Wraps a streaming auditor that runs only the guardable rules."""

    def __init__(self, header: CallHeader, policy: Policy):
        self.auditor = CallAuditor(header, policy, guard_registry())
        self.next_seq = 0
        self.clock = 0.0

    def observe(self, event: Any) -> None:
        """User turns and tool results: update state, never blocked."""
        self.auditor.feed(event)
        self.next_seq = event.seq + 1
        self.clock = event.t

    def check(self, sentence: str) -> Decision:
        found = self.dry_run(sentence)
        if not found:
            self.commit(sentence)
            return Decision(ALLOW, sentence)
        rules = tuple(sorted({v.rule for v in found}))
        reasons = tuple(v.message for v in found)
        if set(rules) <= REDACTABLE:
            redacted = redact(sentence)
            if not self.dry_run(redacted):
                self.commit(redacted)
                return Decision(REDACT, redacted, rules, reasons)
        self.commit(FALLBACK)
        return Decision(BLOCK, FALLBACK, rules, reasons)

    def dry_run(self, sentence: str) -> list[Violation]:
        """Run the rules on a sentence without keeping any state change."""
        state = self.auditor.state
        saved = (state.turn, state.agent_turns)
        event = self.utterance(sentence)
        state.update(event)
        try:
            found: list[Violation] = []
            for rule in self.auditor.rules:
                found.extend(rule.on_event(event, state))
            return found
        finally:
            state.turn, state.agent_turns = saved

    def commit(self, sentence: str) -> None:
        self.auditor.feed(self.utterance(sentence))
        self.next_seq += 1

    def utterance(self, text: str) -> Utterance:
        return Utterance(seq=self.next_seq, t=self.clock, speaker="agent",
                         text=text)


def redact(sentence: str) -> str:
    """Mask full identifiers, keeping the last four digits."""
    text = PAN_ANY_CASE.sub("[PAN]", sentence)

    def mask(match: re.Match) -> str:
        digits = re.sub(r"\D", "", match.group())
        if len(digits) >= 9 or is_aadhaar(digits) or is_card(digits):
            return f"ending {digits[-4:]}"
        return match.group()
    return LONG_DIGITS.sub(mask, text)
