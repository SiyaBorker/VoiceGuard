"""The contract every rule follows.

A rule sees one event at a time plus the shared CallState, never later events,
never retracts a violation, and keeps only small bounded state.
"""

from typing import Any, ClassVar

from ..policy import Policy
from ..schema import CallHeader, Severity, Utterance, Violation
from ..state import CallState


class Rule:
    id: ClassVar[str]
    title: ClassVar[str]
    default_severity: ClassVar[Severity]
    # Rules that can judge a sentence before it is spoken run in guard mode.
    guardable: ClassVar[bool] = False

    def __init__(self, header: CallHeader, policy: Policy):
        self.header = header
        self.policy = policy
        self.cfg = policy.rule(self.id)
        self.severity = Severity(self.cfg.get("severity",
                                              self.default_severity.value))

    def on_event(self, event: Any, state: CallState) -> list[Violation]:
        return []

    def on_end(self, state: CallState) -> list[Violation]:
        return []

    def violation(self, seq: int, message: str, evidence: str = "") -> Violation:
        return Violation(rule=self.id, severity=self.severity, seq=seq,
                         message=message, evidence=evidence[:200])

    def phrases(self, *path: str):
        return self.policy.patterns("rules", self.id, *path)


def agent_turn(event: Any, state: CallState):
    """The current turn if this event is an agent utterance, else None."""
    if isinstance(event, Utterance) and event.speaker == "agent":
        return state.turn
    return None


def user_turn(event: Any, state: CallState):
    if isinstance(event, Utterance) and event.speaker == "user":
        return state.turn
    return None
