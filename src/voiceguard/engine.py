"""Audit one call (streaming) or many calls (batch, exactly once)."""

import json
from collections import Counter
from collections.abc import Iterable, Iterator
from typing import Any

from pydantic import ValidationError

from .policy import Policy
from .rules import REGISTRY, Rule
from .schema import (CallEnd, CallHeader, CallRecord, Status, ToolCall,
                     ToolResult, Verdict, Violation, content_hash)
from .state import CallState


class CallAuditor:
    """Feed events one by one; close() returns the verdict."""

    def __init__(self, header: CallHeader, policy: Policy,
                 registry: dict[str, type[Rule]] | None = None):
        self.header = header
        self.policy = policy
        self.state = CallState(header, policy)
        self.errors: list[str] = []
        self.violations: list[Violation] = []
        self.rules: list[Rule] = []
        for rule_id, cls in sorted((registry or REGISTRY).items()):
            if not policy.enabled(rule_id):
                continue
            try:
                self.rules.append(cls(header, policy))
            except Exception as err:  # noqa: BLE001
                self.errors.append(f"{rule_id} init failed: {err!r}")
        self.last_seq = -1
        self.last_t = 0.0
        self.tool_ids: set[str] = set()
        self.ended = False
        self.closed = False

    def structural_error(self, event: Any) -> str | None:
        if self.ended:
            return f"seq {event.seq}: event after call_end"
        if event.seq <= self.last_seq:
            return f"seq {event.seq}: sequence not increasing"
        if event.t < self.last_t:
            return f"seq {event.seq}: timestamp went backwards"
        if isinstance(event, ToolCall) and event.id in self.tool_ids:
            return f"seq {event.seq}: duplicate tool_call id {event.id!r}"
        if isinstance(event, ToolResult) and event.ref not in self.tool_ids:
            return f"seq {event.seq}: tool_result for unknown call {event.ref!r}"
        return None

    def feed(self, event: Any) -> list[Violation]:
        """Process one event; returns only the new violations."""
        if self.closed:
            raise RuntimeError("feed() after close()")
        error = self.structural_error(event)
        if error:
            self.errors.append(error)
            return []
        self.last_seq, self.last_t = event.seq, event.t
        if isinstance(event, ToolCall):
            self.tool_ids.add(event.id)
        if isinstance(event, CallEnd):
            self.ended = True
        self.state.update(event)
        return self.dispatch(lambda rule: rule.on_event(event, self.state))

    def dispatch(self, call) -> list[Violation]:
        new: list[Violation] = []
        alive: list[Rule] = []
        for rule in self.rules:
            try:
                new.extend(call(rule))
                alive.append(rule)
            except Exception as err:  # noqa: BLE001
                # A crashed rule's state is untrusted, so it is dropped.
                self.errors.append(f"{rule.id} crashed: {err!r}")
        self.rules = alive
        self.violations.extend(new)
        return new

    def close(self, chash: str = "") -> Verdict:
        if not self.closed:
            self.dispatch(lambda rule: rule.on_end(self.state))
            self.closed = True
        found = tuple(sorted(self.violations,
                             key=lambda v: (v.seq, v.rule, v.message)))
        if self.errors:
            status = Status.AUDIT_ERROR
        else:
            status = Status.FLAG if found else Status.PASS
        return Verdict(call_id=self.header.call_id,
                       customer_id=self.header.customer_id,
                       agent_version=self.header.agent_version,
                       status=status, policy_version=self.policy.version,
                       content_hash=chash, violations=found,
                       errors=tuple(self.errors))


def error_verdict(call_id: str, policy: Policy, chash: str,
                  message: str) -> Verdict:
    return Verdict(call_id=call_id, status=Status.AUDIT_ERROR,
                   policy_version=policy.version, content_hash=chash,
                   errors=(message,))


def summarise(err: ValidationError) -> str:
    parts = [f"{'.'.join(map(str, e['loc']))}: {e['msg']}"
             for e in err.errors()[:5]]
    return "schema: " + "; ".join(parts)


def audit_record(raw: Any, policy: Policy,
                 registry: dict[str, type[Rule]] | None = None) -> Verdict:
    return audit_with_record(raw, policy, registry)[0]


def audit_with_record(raw: Any, policy: Policy,
                      registry: dict[str, type[Rule]] | None = None
                      ) -> tuple[Verdict, CallRecord | None]:
    chash = content_hash(raw)
    call_id = raw.get("call_id") if isinstance(raw, dict) else None
    if not isinstance(call_id, str) or not call_id:
        call_id = f"<invalid:{chash}>"
    try:
        record = CallRecord.model_validate(raw)
    except ValidationError as err:
        return error_verdict(call_id, policy, chash, summarise(err)), None
    auditor = CallAuditor(record.header(), policy, registry)
    for event in record.events:
        auditor.feed(event)
    return auditor.close(chash), record


class BatchAuditor:
    """Exactly one verdict per call_id, and every input line accounted for.

    received == PASS + FLAG + AUDIT_ERROR + duplicate + conflict
    """

    def __init__(self, policy: Policy,
                 registry: dict[str, type[Rule]] | None = None, fleet=None):
        self.policy = policy
        self.registry = registry
        self.fleet = fleet
        self.stats: Counter = Counter()
        self.incidents: list[dict[str, str]] = []
        self.seen: dict[str, str] = {}

    def audit_lines(self, lines: Iterable[str]) -> Iterator[Verdict]:
        for line_no, line in enumerate(lines, 1):
            if not line.strip():
                continue
            self.stats["received"] += 1
            try:
                raw = json.loads(line)
            except json.JSONDecodeError as err:
                verdict = error_verdict(f"<unparseable:line-{line_no}>",
                                        self.policy, content_hash(line),
                                        f"json: {err.msg}")
                self.stats[verdict.status.value] += 1
                yield verdict
                continue
            yield from self.audit_one(raw)

    def audit_one(self, raw: Any) -> Iterator[Verdict]:
        verdict, record = audit_with_record(raw, self.policy, self.registry)
        first_hash = self.seen.get(verdict.call_id)
        if first_hash == verdict.content_hash:
            self.stats["duplicate"] += 1
            return
        if first_hash is not None:
            self.stats["conflict"] += 1
            self.incidents.append({"call_id": verdict.call_id,
                                   "first_hash": first_hash,
                                   "conflicting_hash": verdict.content_hash})
            return
        self.seen[verdict.call_id] = verdict.content_hash
        if self.fleet is not None and record is not None:
            verdict = self.fleet.observe(record, verdict)
        self.stats[verdict.status.value] += 1
        yield verdict

    def conserved(self) -> bool:
        s = self.stats
        return s["received"] == (s["PASS"] + s["FLAG"] + s["AUDIT_ERROR"]
                                 + s["duplicate"] + s["conflict"])
