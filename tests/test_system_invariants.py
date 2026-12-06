"""Property tests for the framework's own guarantees, SYS-1 to SYS-8."""

import json
import random

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from voiceguard.engine import BatchAuditor, CallAuditor, audit_record
from voiceguard.fleet import Fleet
from voiceguard.generator.builder import CallBuilder
from voiceguard.masking import mask_pii
from voiceguard.rules import REGISTRY, Rule
from voiceguard.schema import CallRecord, Severity, Status

SETTINGS = settings(max_examples=150, deadline=None,
                    suppress_health_check=[HealthCheck.function_scoped_fixture])
TIMEZONES = ["Asia/Kolkata", "Asia/Dubai", "America/New_York", "UTC"]
TOOLS = ["verify_identity", "get_dues", "send_otp", "verify_otp",
         "take_payment", "log_opt_out", "send_sms"]
PHRASES = ["Your EMI is overdue", "This call is recorded", "Stop calling me",
           "Rs 12,450 due on 10th December", "police", "yes", "I am an AI",
           "Kaveri Finance", "share the OTP", "5067 1234 9981"]


@st.composite
def traces(draw):
    events, clock, open_calls = [], 0.0, []
    for i in range(draw(st.integers(0, 25))):
        clock += draw(st.floats(0, 5, allow_nan=False))
        kind = draw(st.sampled_from(["agent", "user", "call", "result"]))
        base = {"seq": len(events), "t": round(clock, 3)}
        if kind in ("agent", "user"):
            text = draw(st.one_of(st.sampled_from(PHRASES),
                                  st.text(max_size=60)))
            events.append({**base, "type": "utterance", "speaker": kind,
                           "text": text})
        elif kind == "call" or not open_calls:
            open_calls.append(f"t{i}")
            events.append({**base, "type": "tool_call", "id": f"t{i}",
                           "name": draw(st.sampled_from(TOOLS)), "args": {}})
        else:
            events.append({**base, "type": "tool_result",
                           "ref": open_calls.pop(0), "ok": draw(st.booleans()),
                           "data": {"verified": draw(st.booleans())}})
    if draw(st.booleans()):
        events.append({"seq": len(events), "t": round(clock + 1, 3),
                       "type": "call_end", "reason": "hangup"})
    return events


@st.composite
def calls(draw):
    hour, minute = draw(st.integers(0, 23)), draw(st.integers(0, 59))
    builder = CallBuilder(
        call_id=draw(st.text("abcdef0123", min_size=1, max_size=8)),
        local=f"2026-12-{draw(st.integers(1, 28)):02d}T{hour:02d}:{minute:02d}",
        tz=draw(st.sampled_from(TIMEZONES)))
    return {**builder.build(), "events": draw(traces())}


@SETTINGS
@given(calls())
def test_sys4_deterministic_and_key_order_free(policy, raw):
    first = audit_record(raw, policy)
    items = list(json.loads(json.dumps(raw)).items())
    random.Random(0).shuffle(items)
    second = audit_record(dict(items), policy)
    assert first.to_json() == second.to_json()
    assert first.policy_version == policy.version


@SETTINGS
@given(calls())
def test_sys5_stream_equals_batch_and_sys6_monotonic(policy, raw):
    batch = audit_record(raw, policy)
    record = CallRecord.model_validate(raw)
    auditor = CallAuditor(record.header(), policy)
    emitted = []
    for event in record.events:
        emitted.extend(auditor.feed(event))
        assert all(v in auditor.violations for v in emitted)
    final = auditor.close(batch.content_hash)
    assert final.to_json() == batch.to_json()
    assert set(emitted) <= set(final.violations)


@SETTINGS
@given(calls())
def test_sys7_evidence_points_to_real_event(policy, raw):
    seqs = {e["seq"] for e in raw["events"]}
    for found in audit_record(raw, policy).violations:
        assert found.seq == -1 or found.seq in seqs


def test_sys3_schema_errors_fail_closed(policy):
    good = CallBuilder().build()
    bad = [
        {**good, "started_at": "2026-12-07T10:00:00"},
        {**good, "customer_tz": "Mars/Olympus"},
        {**good, "unexpected": 1},
        {k: v for k, v in good.items() if k != "events"},
        {k: v for k, v in good.items() if k != "caller_id"},
        ["not", "a", "dict"],
        None,
    ]
    for raw in bad:
        assert audit_record(raw, policy).status is Status.AUDIT_ERROR


def test_sys3_trace_errors_fail_closed(policy):
    def event(seq, t=0.0, **kw):
        return {"seq": seq, "t": t, **kw}
    said = {"type": "utterance", "speaker": "agent", "text": "hi"}
    cases = {
        "repeated seq": [event(1, **said), event(1, **said)],
        "time backwards": [event(0, 5.0, **said), event(1, 1.0, **said)],
        "dangling result": [event(0, type="tool_result", ref="x", ok=True)],
        "duplicate tool id": [event(0, type="tool_call", id="a", name="n"),
                              event(1, type="tool_call", id="a", name="n")],
        "event after end": [event(0, type="call_end"), event(1, **said)],
    }
    for name, events in cases.items():
        raw = {**CallBuilder().build(), "events": events}
        assert audit_record(raw, policy).status is Status.AUDIT_ERROR, name


class Exploding(Rule):
    id, title, default_severity = "INV-XX", "crashes on purpose", Severity.HIGH

    def on_event(self, event, state):
        raise ZeroDivisionError("boom")


def test_sys3_crashing_rule_fails_closed(policy):
    raw = CallBuilder().end().build()
    verdict = audit_record(raw, policy, {**REGISTRY, "INV-XX": Exploding})
    assert verdict.status is Status.AUDIT_ERROR
    assert any("INV-XX crashed" in e for e in verdict.errors)


@SETTINGS
@given(st.lists(st.tuples(calls(), st.sampled_from(
    ["once", "dup", "conflict", "garbage"])), max_size=15))
def test_sys1_exactly_once_and_sys2_conservation(policy, batch):
    lines = []
    for raw, mode in batch:
        line = json.dumps(raw)
        lines.append(line)
        if mode == "dup":
            lines.append(line)
        elif mode == "conflict":
            lines.append(json.dumps({**raw, "agent_version": "changed"}))
        elif mode == "garbage":
            lines.append("{not json")
    auditor = BatchAuditor(policy, fleet=Fleet(policy))
    ids = [v.call_id for v in auditor.audit_lines(lines)]
    assert len(ids) == len(set(ids))
    assert auditor.conserved()
    assert auditor.stats["received"] == len(lines)


@SETTINGS
@given(st.text(max_size=80))
def test_sys8_reports_never_show_full_identifiers(text):
    masked = mask_pii(text + " 5067 1234 9981 ABCPE1234F 4111 1111 1111 1111")
    assert "506712349981" not in masked.replace(" ", "")
    assert "abcpe1234f" not in masked.lower()
    assert "4111111111111111" not in masked.replace(" ", "")
