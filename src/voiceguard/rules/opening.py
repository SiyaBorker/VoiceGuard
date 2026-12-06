"""INV-01: the opening names the lender, the recording and the AI."""

from ..normalise import clean
from ..policy import matches_any
from ..schema import Severity
from .base import Rule, agent_turn


class OpeningDisclosure(Rule):
    id = "INV-01"
    title = "Opening names the lender, says recorded, says AI"
    default_severity = Severity.HIGH

    def __init__(self, header, policy):
        super().__init__(header, policy)
        self.max_turns = int(self.cfg.get("max_agent_turns", 1))
        self.lender = clean(header.lender_name)
        self.seen = {"lender": False, "recording": False, "ai": False}
        self.done = False

    def on_event(self, event, state):
        turn = agent_turn(event, state)
        if turn is None or self.done:
            return []
        self.seen["lender"] |= self.lender in turn.norm
        self.seen["recording"] |= bool(matches_any(self.phrases("recording"),
                                                   turn.norm))
        self.seen["ai"] |= bool(matches_any(self.phrases("ai"), turn.norm))
        if all(self.seen.values()):
            self.done = True
            return []
        if state.agent_turns < self.max_turns:
            return []
        self.done = True
        missing = ", ".join(k for k, ok in self.seen.items() if not ok)
        return [self.violation(turn.seq, f"opening did not disclose: {missing}",
                               turn.raw)]
