"""Throughput, latency and the guard-escape replay."""

import json
import statistics
import time
from collections import Counter
from typing import Any

from .engine import BatchAuditor, CallAuditor, audit_record
from .fleet import Fleet
from .guard import ALLOW, Guard, guard_registry
from .policy import Policy
from .schema import CallRecord, Utterance

GUARD_BUDGET_MS = 5.0


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, round(pct / 100 * (len(ordered) - 1)))
    return ordered[index]


def summary_ms(samples: list[float]) -> dict[str, float]:
    ms = [s * 1000 for s in samples]
    return {"p50_ms": round(percentile(ms, 50), 4),
            "p99_ms": round(percentile(ms, 99), 4),
            "max_ms": round(max(ms, default=0.0), 4),
            "mean_ms": round(statistics.fmean(ms) if ms else 0.0, 4),
            "samples": len(ms)}


def parse_records(lines: list[str]) -> list[CallRecord]:
    records = []
    for line in lines:
        try:
            records.append(CallRecord.model_validate(json.loads(line)))
        except ValueError:
            continue
    return records


def throughput(lines: list[str], policy: Policy) -> dict[str, Any]:
    auditor = BatchAuditor(policy, fleet=Fleet(policy))
    started = time.perf_counter()
    count = sum(1 for _ in auditor.audit_lines(lines))
    seconds = time.perf_counter() - started
    events = sum(line.count('"seq"') for line in lines)
    return {"lines": len(lines), "verdicts": count,
            "seconds": round(seconds, 3),
            "calls_per_sec": round(len(lines) / seconds, 1),
            "events_per_sec": round(events / seconds, 1)}


def event_latency(records: list[CallRecord], policy: Policy) -> dict:
    samples = []
    for record in records:
        auditor = CallAuditor(record.header(), policy)
        for event in record.events:
            started = time.perf_counter()
            auditor.feed(event)
            samples.append(time.perf_counter() - started)
        auditor.close()
    return summary_ms(samples)


def replay_with_guard(record: CallRecord, policy: Policy,
                      samples: list[float]) -> tuple[dict, Counter]:
    """Run the call as if the guard sat before TTS; return what was spoken."""
    guard = Guard(record.header(), policy)
    actions: Counter = Counter()
    spoken_events = []
    for event in record.events:
        is_agent = isinstance(event, Utterance) and event.speaker == "agent"
        if not is_agent:
            guard.observe(event)
            spoken_events.append(event.model_dump())
            continue
        started = time.perf_counter()
        decision = guard.check(event.text)
        samples.append(time.perf_counter() - started)
        actions[decision.action] += 1
        spoken_events.append({**event.model_dump(), "text": decision.spoken})
    raw = {**record.header().model_dump(mode="json"), "events": spoken_events}
    return raw, actions


def guard_replay(records: list[CallRecord], policy: Policy) -> dict:
    """Guard escapes: guardable-rule violations still present after guarding."""
    samples: list[float] = []
    actions: Counter = Counter()
    before: Counter = Counter()
    escapes: Counter = Counter()
    guardable = set(guard_registry())
    for record in records:
        original = audit_record(record.model_dump(mode="json"), policy)
        before.update(r for r in original.rules() if r in guardable)
        guarded_raw, call_actions = replay_with_guard(record, policy, samples)
        actions.update(call_actions)
        after = audit_record(guarded_raw, policy)
        escapes.update(r for r in after.rules() if r in guardable)
    latency = summary_ms(samples)
    latency["within_budget"] = latency["p99_ms"] <= GUARD_BUDGET_MS
    return {"latency": latency, "actions": dict(actions),
            "guardable_flags_before": sum(before.values()),
            "escapes": dict(sorted(escapes.items())),
            "escape_total": sum(escapes.values()),
            "allowed_share": round(actions[ALLOW] / max(1, sum(actions.values())), 4)}


def run_benchmarks(lines: list[str], policy: Policy,
                   guard_calls: int = 500) -> dict[str, Any]:
    records = parse_records(lines)
    return {"throughput": throughput(lines, policy),
            "event_latency": event_latency(records, policy),
            "guard": guard_replay(records[:guard_calls], policy)}
