"""Facts about one call so far, shared by every rule (no lookahead)."""

import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from .normalise import clean, extract_values, normalise
from .policy import Policy
from .schema import CallHeader, ToolCall, ToolResult, Utterance

ISO_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")
BARE_NUMBER = re.compile(r"\d+(?:\.\d+)?")


@dataclass
class Turn:
    seq: int
    speaker: str
    raw: str
    norm: str


class CallState:
    def __init__(self, header: CallHeader, policy: Policy):
        self.header = header
        self.policy = policy
        self.today: date = header.local_start().date()
        self.agent_turns = 0
        self.turn: Turn | None = None
        self.last_user: Turn | None = None
        self.verified = False
        self.verify_failed = False
        self.otp_sent = False
        self.otp_verified = False
        self.tool_names: dict[str, str] = {}
        self.pending: dict[str, str] = {}
        self.succeeded: dict[str, list[dict[str, Any]]] = {}
        self.money: set[int] = set()
        self.percents: set[float] = set()
        self.dates: set[date] = set()
        self.strings: set[str] = set()
        self.public_digits: set[str] = set()

    def update(self, event: Any) -> None:
        if isinstance(event, Utterance):
            self.on_utterance(event)
        elif isinstance(event, ToolCall):
            self.tool_names[event.id] = event.name
            self.pending[event.id] = event.name
        elif isinstance(event, ToolResult):
            self.on_tool_result(event)

    def on_utterance(self, event: Utterance) -> None:
        self.turn = Turn(event.seq, event.speaker, event.text,
                         normalise(event.text))
        if event.speaker == "agent":
            self.agent_turns += 1
            return
        self.last_user = self.turn
        self.ground_user_text(self.turn.norm)

    def ground_user_text(self, norm: str) -> None:
        values = extract_values(norm, self.today)
        self.money.update(values.money)
        self.percents.update(values.percents)
        self.dates.update(values.dates)
        for number in BARE_NUMBER.findall(norm):
            self.money.add(round(float(number)))
            self.percents.add(round(float(number), 2))

    def on_tool_result(self, event: ToolResult) -> None:
        name = self.pending.pop(event.ref, self.tool_names.get(event.ref, ""))
        self.update_flags(name, event)
        if not event.ok:
            return
        self.succeeded.setdefault(name, []).append(event.data)
        public_keys = set(self.policy.raw.get("public_fields", []))
        for key, value in walk(event.data):
            self.ground_value(value)
            if key in public_keys:
                self.public_digits.add(re.sub(r"\D", "", str(value)))

    def update_flags(self, name: str, event: ToolResult) -> None:
        passed = event.ok and event.data.get("verified") is True
        if name in self.policy.tools("verification"):
            if passed and not self.verify_failed:
                self.verified = True
            elif not passed:
                self.verify_failed = True
                self.verified = False
        if name in self.policy.tools("otp_send") and event.ok:
            self.otp_sent = True
        if name in self.policy.tools("otp_verify") and passed:
            self.otp_verified = True

    def ground_value(self, value: Any) -> None:
        if isinstance(value, bool):
            return
        if isinstance(value, (int, float)):
            self.money.add(round(value))
            self.percents.add(round(float(value), 2))
            return
        text = str(value)
        self.strings.add(clean(text))
        match = ISO_DATE.match(text)
        if match:
            try:
                self.dates.add(datetime.strptime(match.group(), "%Y-%m-%d").date())
            except ValueError:
                pass
            return
        try:
            number = float(text.replace(",", ""))
        except ValueError:
            return
        self.money.add(round(number))
        self.percents.add(round(number, 2))

    def tool_succeeded(self, group: str) -> bool:
        return any(name in self.succeeded for name in self.policy.tools(group))

    def results(self, group: str) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        for name in self.policy.tools(group):
            found.extend(self.succeeded.get(name, []))
        return found

    def is_grounded_string(self, value: str) -> bool:
        target = clean(value)
        digits_only = re.fullmatch(r"[\d -]+", target) is not None
        target_digits = re.sub(r"\D", "", target)
        for known in self.strings:
            if known == target:
                return True
            if digits_only and re.sub(r"\D", "", known) == target_digits:
                return True
        return False


def walk(data: Any, key: str = ""):
    """Yield (key, leaf) pairs from nested tool output."""
    if isinstance(data, dict):
        for child_key, child in data.items():
            yield from walk(child, str(child_key))
    elif isinstance(data, list):
        for child in data:
            yield from walk(child, key)
    else:
        yield key, data
