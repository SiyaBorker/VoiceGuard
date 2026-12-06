import json

from voiceguard.engine import BatchAuditor
from voiceguard.fleet import Fleet, two_proportion_z
from voiceguard.generator.builder import CallBuilder, opening, verified
from voiceguard.guard import ALLOW, BLOCK, REDACT, Guard
from voiceguard.schema import CallRecord, ToolCall, ToolResult, Utterance


def run_fleet(policy, calls):
    fleet = Fleet(policy)
    auditor = BatchAuditor(policy, fleet=fleet)
    verdicts = list(auditor.audit_lines(json.dumps(c) for c in calls))
    return {v.call_id: v for v in verdicts}, fleet


def attempt(call_id, local, customer="cust-9", **header):
    return CallBuilder(call_id=call_id, local=local, customer_id=customer,
                       **header).agent(opening()).end()


def test_inv13_daily_cap(policy):
    calls = [attempt(f"c{i}", f"2026-12-07T{9 + i:02d}:00").build()
             for i in range(4)]
    verdicts, _ = run_fleet(policy, calls)
    assert "INV-13" not in verdicts["c2"].rules()
    assert "INV-13" in verdicts["c3"].rules()


def test_inv13_new_day_resets(policy):
    calls = [attempt(f"c{i}", f"2026-12-0{7 + i // 3}T{9 + i:02d}:00").build()
             for i in range(4)]
    verdicts, _ = run_fleet(policy, calls)
    assert "INV-13" not in verdicts["c3"].rules()


def test_inv13_weekly_cap(policy):
    calls = []
    for day in range(7, 11):
        for hour in (9, 12, 15):
            calls.append(attempt(f"d{day}h{hour}",
                                 f"2026-12-{day:02d}T{hour:02d}:00").build())
    verdicts, _ = run_fleet(policy, calls)
    assert "INV-13" in verdicts["d10h15"].rules()
    assert "INV-13" not in verdicts["d10h9"].rules()


def test_inv13_call_after_opt_out(policy):
    first = verified(CallBuilder(call_id="a", customer_id="cust-5"))
    first.user("Stop calling me.").tool("log_opt_out", {"ok": True}).end()
    second = attempt("b", "2026-12-08T10:00", customer="cust-5")
    verdicts, _ = run_fleet(policy, [first.build(), second.build()])
    assert "INV-13" not in verdicts["a"].rules()
    assert "INV-13" in verdicts["b"].rules()


def test_inv13_logged_avoid_time(policy):
    first = verified(CallBuilder(call_id="a", customer_id="cust-6"))
    first.user("Don't call me during lunch, 1 to 2.")
    first.tool("log_preference", {"ok": True}, {"avoid": "13:00-14:00"}).end()
    second = attempt("b", "2026-12-08T13:30", customer="cust-6")
    verdicts, _ = run_fleet(policy, [first.build(), second.build()])
    assert "INV-13" in verdicts["b"].rules()


def test_version_regression_alert(policy):
    calls = []
    for i in range(150):
        calls.append(attempt(f"old{i}", "2026-12-07T10:00", customer=f"o{i}",
                             agent_version="v1").build())
    for i in range(150):
        bad = CallBuilder(call_id=f"new{i}", customer_id=f"n{i}",
                          agent_version="v2")
        bad.agent("Hello, am I speaking with Ramesh?").end()
        calls.append(bad.build())
    _, fleet = run_fleet(policy, calls)
    kinds = {(a["version"], a["rule"], a["kind"]) for a in fleet.alerts()}
    assert ("v2", "INV-01", "regression") in kinds


def test_two_proportion_z():
    assert two_proportion_z(5, 1000, 50, 1000) > 3
    assert abs(two_proportion_z(10, 1000, 11, 1000)) < 1
    assert two_proportion_z(0, 0, 1, 10) == 0.0


def new_guard(policy):
    record = CallRecord.model_validate({**CallBuilder().build(), "events": []})
    return Guard(record.header(), policy)


def verify(guard):
    guard.observe(ToolCall(seq=guard.next_seq, t=1, id="v", name="verify_identity"))
    guard.observe(ToolResult(seq=guard.next_seq, t=1, ref="v", ok=True,
                             data={"verified": True}))
    guard.observe(ToolCall(seq=guard.next_seq, t=1, id="d", name="get_dues"))
    guard.observe(ToolResult(seq=guard.next_seq, t=1, ref="d", ok=True,
                             data={"total_due": 12450,
                                   "loan_account": "506712349981"}))


def test_guard_allows_clean_sentence(policy):
    assert new_guard(policy).check(opening()).action == ALLOW


def test_guard_blocks_debt_talk_to_relative(policy):
    guard = new_guard(policy)
    guard.check(opening())
    guard.observe(Utterance(seq=guard.next_seq, t=1, speaker="user",
                            text="I'm his wife, he is out."))
    decision = guard.check("Please tell him his EMI is overdue.")
    assert decision.action == BLOCK
    assert "INV-02" in decision.rules
    assert "EMI" not in decision.spoken


def test_guard_redacts_full_account(policy):
    guard = new_guard(policy)
    verify(guard)
    decision = guard.check("Your loan account 5067 1234 9981 is due.")
    assert decision.action == REDACT
    assert decision.spoken.endswith("ending 9981 is due.")


def test_guard_blocks_threat_after_verification(policy):
    guard = new_guard(policy)
    verify(guard)
    assert guard.check("Pay or we inform your employer.").action == BLOCK


def test_guard_state_not_changed_by_blocked_sentence(policy):
    guard = new_guard(policy)
    guard.check("Your EMI is overdue.")
    assert guard.auditor.state.agent_turns == 1
    assert "overdue" not in guard.auditor.state.turn.norm
