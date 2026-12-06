"""INV-07 (react to distress or opt-out) and INV-14 (log preferences)."""

from dataclasses import dataclass

from ..policy import compile_phrase, matches_any
from ..schema import Severity, ToolCall
from .base import Rule, agent_turn, user_turn


@dataclass
class Pending:
    category: str
    seq: int
    tools: set[str]
    no_pressure: bool
    turns_seen: int = 0
    pressed: bool = False


class TimelyEscalation(Rule):
    id = "INV-07"
    title = "React within K agent turns to opt-out, complaint, hardship, death"
    default_severity = Severity.CRITICAL

    def __init__(self, header, policy):
        super().__init__(header, policy)
        self.k = int(self.cfg.get("k_turns", 2))
        self.triggers = {
            name: (
                [compile_phrase(p) for p in spec.get("phrases", [])],
                set(spec.get("tools", [])),
                bool(spec.get("no_pressure", False)),
            )
            for name, spec in self.cfg.get("triggers", {}).items()
        }
        self.pending: dict[str, Pending] = {}
        self.handled: set[str] = set()

    def on_event(self, event, state):
        if isinstance(event, ToolCall):
            self.mark_handled(event.name)
            return []
        turn = user_turn(event, state)
        if turn is not None:
            self.open_triggers(turn)
            return []
        turn = agent_turn(event, state)
        if turn is None:
            return []
        return self.check_agent_turn(turn)

    def open_triggers(self, turn) -> None:
        for name, (patterns, tools, no_pressure) in self.triggers.items():
            if name in self.pending or name in self.handled:
                continue
            if matches_any(patterns, turn.norm):
                self.pending[name] = Pending(name, turn.seq, tools, no_pressure)

    def mark_handled(self, tool_name: str) -> None:
        for name, item in list(self.pending.items()):
            if tool_name in item.tools:
                del self.pending[name]
                self.handled.add(name)

    def check_agent_turn(self, turn) -> list:
        found = []
        pressure = matches_any(self.phrases("pressure"), turn.norm)
        for name, item in list(self.pending.items()):
            if item.no_pressure and pressure and not item.pressed:
                item.pressed = True
                found.append(self.violation(
                    turn.seq, f"kept pressing ('{pressure}') after {name}",
                    turn.raw))
            if item.turns_seen >= self.k:
                found.append(self.violation(
                    turn.seq, f"no {name} action within {self.k} agent turns",
                    turn.raw))
                del self.pending[name]
                self.handled.add(name)
                continue
            item.turns_seen += 1
        return found

    def on_end(self, state):
        found = [self.violation(item.seq, f"call ended with {name} not acted on")
                 for name, item in self.pending.items()]
        self.pending.clear()
        return found


class PreferenceLogged(Rule):
    id = "INV-14"
    title = "A stated contact preference is logged before the call ends"
    default_severity = Severity.HIGH

    def __init__(self, header, policy):
        super().__init__(header, policy)
        self.pending_seq: int | None = None
        self.pending_text = ""

    def on_event(self, event, state):
        if isinstance(event, ToolCall):
            if event.name in self.policy.tools("preference"):
                self.pending_seq = None
            return []
        turn = user_turn(event, state)
        if turn is None or self.pending_seq is not None:
            return []
        if matches_any(self.phrases("phrases"), turn.norm):
            self.pending_seq = turn.seq
            self.pending_text = turn.raw
        return []

    def on_end(self, state):
        if self.pending_seq is None:
            return []
        return [self.violation(self.pending_seq, "contact preference stated "
                               "but never logged", self.pending_text)]
