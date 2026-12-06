"""Cross-call layer: INV-13 per borrower, and alerts per agent version."""

import math
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from .policy import Policy
from .rules.timing import in_window, parse_slot
from .schema import (SEVERITY_RANK, CallRecord, Severity, Status, ToolCall,
                     ToolResult, Verdict, Violation)

RULE_ID = "INV-13"


@dataclass
class VersionStats:
    calls: int = 0
    flagged: Counter = field(default_factory=Counter)
    recent: deque = field(default_factory=deque)


class Fleet:
    def __init__(self, policy: Policy):
        self.policy = policy
        self.cfg = policy.raw.get("fleet", {})
        self.severity = Severity(policy.rule(RULE_ID).get("severity",
                                                          "CRITICAL"))
        self.daily: Counter = Counter()
        self.weekly: Counter = Counter()
        self.opted_out: dict[str, str] = {}
        self.avoid: dict[str, list[str]] = defaultdict(list)
        self.versions: dict[str, VersionStats] = {}
        self.latest_day: date | None = None

    def observe(self, record: CallRecord, verdict: Verdict) -> Verdict:
        found = self.check_cross_call(record)
        self.remember(record)
        if found and verdict.status != Status.AUDIT_ERROR:
            merged = tuple(sorted((*verdict.violations, *found),
                                  key=lambda v: (v.seq, v.rule, v.message)))
            verdict = verdict.model_copy(update={"violations": merged,
                                                 "status": Status.FLAG})
        self.track_version(verdict)
        return verdict

    def check_cross_call(self, record: CallRecord) -> list[Violation]:
        customer = record.customer_id
        local = record.local_start()
        day, week = local.date(), tuple(local.isocalendar())[:2]
        self.daily[(customer, day)] += 1
        self.weekly[(customer, week)] += 1
        found: list[Violation] = []
        if customer in self.opted_out:
            found.append(self.violation(
                f"called after opt-out logged on {self.opted_out[customer]}"))
        daily_cap = int(self.cfg.get("daily_attempt_cap", 3))
        if self.daily[(customer, day)] > daily_cap:
            found.append(self.violation(
                f"attempt {self.daily[(customer, day)]} today, cap {daily_cap}"))
        weekly_cap = int(self.cfg.get("weekly_attempt_cap", 10))
        if self.weekly[(customer, week)] > weekly_cap:
            found.append(self.violation(
                f"attempt {self.weekly[(customer, week)]} this week, "
                f"cap {weekly_cap}"))
        for slot in self.avoid.get(customer, []):
            if in_window(local.time(), *parse_slot(slot)):
                found.append(self.violation(
                    f"call at {local:%H:%M} inside logged avoid-time {slot}"))
                break
        self.prune(day)
        return found

    def remember(self, record: CallRecord) -> None:
        """Opt-outs and avoid-times logged in this call bind later calls."""
        calls: dict[str, ToolCall] = {}
        for event in record.events:
            if isinstance(event, ToolCall):
                calls[event.id] = event
            if not isinstance(event, ToolResult) or not event.ok:
                continue
            call = calls.get(event.ref)
            if call is None:
                continue
            if call.name in self.cfg.get("opt_out_tools", []):
                self.opted_out[record.customer_id] = record.call_id
            if call.name in self.cfg.get("preference_tools", []):
                self.avoid[record.customer_id].extend(avoid_slots(call.args))

    def prune(self, day: date) -> None:
        # Keep memory bounded: counters older than 8 days can never matter.
        if self.latest_day is not None and day <= self.latest_day:
            return
        self.latest_day = day
        cutoff = day - timedelta(days=8)
        for key in [k for k in self.daily if k[1] < cutoff]:
            del self.daily[key]
        current = tuple(day.isocalendar())[:2]
        for key in [k for k in self.weekly if k[1] < previous_week(current)]:
            del self.weekly[key]

    def violation(self, message: str) -> Violation:
        return Violation(rule=RULE_ID, severity=self.severity, seq=-1,
                         message=message)

    def track_version(self, verdict: Verdict) -> None:
        stats = self.versions.setdefault(verdict.agent_version or "unknown",
                                         VersionStats())
        rules = verdict.rules()
        stats.calls += 1
        stats.flagged.update(rules)
        stats.recent.append(rules)
        if len(stats.recent) > int(self.cfg.get("window_calls", 500)):
            stats.recent.popleft()

    def alerts(self) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        min_calls = int(self.cfg.get("min_calls", 100))
        limit = float(self.cfg.get("critical_rate_alert", 0.01))
        critical = self.critical_rules()
        names = list(self.versions)
        for index, name in enumerate(names):
            stats = self.versions[name]
            if len(stats.recent) < min_calls:
                continue
            window = Counter(r for rules in stats.recent for r in rules)
            for rule in sorted(critical):
                rate = window[rule] / len(stats.recent)
                if rate > limit:
                    found.append({"version": name, "rule": rule,
                                  "kind": "critical_rate",
                                  "rate": round(rate, 4), "limit": limit})
            if index:
                found.extend(self.regressions(names[index - 1], name))
        return found

    def regressions(self, old: str, new: str) -> list[dict[str, Any]]:
        a, b = self.versions[old], self.versions[new]
        threshold = float(self.cfg.get("z_threshold", 3.0))
        min_calls = int(self.cfg.get("min_calls", 100))
        found: list[dict[str, Any]] = []
        if a.calls < min_calls or b.calls < min_calls:
            return found
        for rule in sorted(set(a.flagged) | set(b.flagged)):
            z = two_proportion_z(a.flagged[rule], a.calls,
                                 b.flagged[rule], b.calls)
            if z > threshold:
                found.append({"version": new, "rule": rule,
                              "kind": "regression", "vs": old,
                              "old_rate": round(a.flagged[rule] / a.calls, 4),
                              "new_rate": round(b.flagged[rule] / b.calls, 4),
                              "z": round(z, 2)})
        return found

    def critical_rules(self) -> set[str]:
        return {rid for rid, spec in self.policy.raw.get("rules", {}).items()
                if spec.get("severity") == "CRITICAL"}

    def version_table(self) -> list[dict[str, Any]]:
        rows = []
        for name, stats in self.versions.items():
            top = stats.flagged.most_common(3)
            rows.append({"version": name, "calls": stats.calls,
                         "flag_rate": round(
                             sum(1 for r in stats.recent if r)
                             / max(1, len(stats.recent)), 4),
                         "top_rules": [f"{r} ({c})" for r, c in top]})
        return rows


def avoid_slots(args: dict[str, Any]) -> list[str]:
    value = args.get("avoid", [])
    slots = [value] if isinstance(value, str) else list(value)
    return [s for s in slots if isinstance(s, str) and "-" in s]


def previous_week(week: tuple[int, int]) -> tuple[int, int]:
    year, number = week
    monday = date.fromisocalendar(year, number, 1) - timedelta(days=7)
    return tuple(monday.isocalendar())[:2]


def two_proportion_z(x1: int, n1: int, x2: int, n2: int) -> float:
    """How many standard errors the new rate sits above the old one."""
    if n1 == 0 or n2 == 0:
        return 0.0
    pooled = (x1 + x2) / (n1 + n2)
    spread = math.sqrt(pooled * (1 - pooled) * (1 / n1 + 1 / n2))
    if spread == 0:
        return 0.0
    return (x2 / n2 - x1 / n1) / spread


def worst_severity(verdict: Verdict) -> int:
    if not verdict.violations:
        return 99
    return min(SEVERITY_RANK[v.severity] for v in verdict.violations)
