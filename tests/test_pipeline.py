import json
import re

from voiceguard.bench import percentile, run_benchmarks
from voiceguard.cli import main
from voiceguard.engine import BatchAuditor, audit_record
from voiceguard.evaluation import evaluate
from voiceguard.fleet import Fleet
from voiceguard.generator.golden import golden_cases
from voiceguard.generator.synth import GenConfig, generate
from voiceguard.rules import ALL_RULE_IDS


def audit(lines, policy):
    auditor = BatchAuditor(policy, fleet=Fleet(policy))
    return list(auditor.audit_lines(lines)), auditor


def test_generator_is_deterministic():
    first = generate(GenConfig(n_calls=200, seed=5))
    second = generate(GenConfig(n_calls=200, seed=5))
    assert first == second


def test_dev_split_labels_match_exactly(policy):
    lines, labels = generate(GenConfig(n_calls=600, seed=9, split="dev"))
    verdicts, auditor = audit(lines, policy)
    result = evaluate(verdicts, labels, list(ALL_RULE_IDS)).to_dict()
    assert auditor.conserved()
    assert result["overall"]["fp"] == 0
    assert result["overall"]["fn"] == 0
    assert result["status_accuracy"] == 1.0


def test_fresh_split_has_no_false_alarms(policy):
    lines, labels = generate(GenConfig(n_calls=600, seed=9, split="fresh"))
    verdicts, _ = audit(lines, policy)
    result = evaluate(verdicts, labels, list(ALL_RULE_IDS)).to_dict()
    assert result["overall"]["fp"] == 0
    assert result["overall"]["recall"] > 0.8


def test_tuned_splits_stay_clean(policy):
    for split in ("test", "hold"):
        lines, labels = generate(GenConfig(n_calls=600, seed=9, split=split))
        verdicts, _ = audit(lines, policy)
        result = evaluate(verdicts, labels, list(ALL_RULE_IDS)).to_dict()
        assert result["overall"]["fp"] == 0, split
        assert result["overall"]["recall"] > 0.97, split


def test_every_rule_is_exercised_by_the_generator():
    _, labels = generate(GenConfig(n_calls=1500, seed=4))
    planted = {rule for lab in labels for rule in lab["expected"]}
    assert planted == set(ALL_RULE_IDS)


def test_redeliveries_are_counted_once(policy):
    lines, labels = generate(GenConfig(n_calls=300, seed=2,
                                       duplicate_share=0.2))
    verdicts, auditor = audit(lines, policy)
    assert auditor.stats["duplicate"] > 0
    assert len(verdicts) == len({v.call_id for v in verdicts}) == len(labels)


def test_evaluation_counts_fp_and_fn(policy):
    lines, labels = generate(GenConfig(n_calls=50, seed=3, clean_share=0.0,
                                       malformed_share=0.0))
    verdicts, _ = audit(lines, policy)
    wrong = [{**lab, "expected": ["INV-99"]} for lab in labels
             if lab["expected"]][:1]
    result = evaluate(verdicts, wrong, list(ALL_RULE_IDS))
    assert result.rules["INV-99"].fn == 1
    assert result.overall().fp >= 1


def test_golden_known_good_cases(policy):
    known_gaps = set()
    for raw, expected, _ in golden_cases():
        if raw["call_id"] in known_gaps:
            continue
        assert sorted(audit_record(raw, policy).rules()) == sorted(expected), \
            raw["call_id"]


def test_percentile_edges():
    assert percentile([], 99) == 0.0
    assert percentile([5.0], 50) == 5.0
    assert percentile([1.0, 2.0, 3.0, 4.0], 100) == 4.0


def test_guard_stays_within_budget(policy):
    lines, _ = generate(GenConfig(n_calls=150, seed=6))
    bench = run_benchmarks(lines, policy, guard_calls=100)
    assert bench["guard"]["latency"]["within_budget"]
    assert bench["guard"]["escape_total"] == 0


def test_run_writes_masked_report(tmp_path):
    assert main(["run", "--calls", "400", "--guard-calls", "50",
                 "--out", str(tmp_path)]) == 0
    html = (tmp_path / "report.html").read_text()
    metrics = json.loads((tmp_path / "metrics.json").read_text())
    assert "VoiceGuard audit report" in html
    assert metrics["conserved"]
    traces = (tmp_path / "traces.jsonl").read_text()
    accounts = set(re.findall(r'"loan_account": "(\d+)"', traces))
    assert accounts
    assert not any(account in html for account in accounts)


def test_external_check_flags_threats_not_polite_calls(policy, tmp_path):
    from voiceguard.external import run_external

    def row(call_id, style, level, lines):
        meta = {"context": {"amount": 8000, "due_date": "15th November",
                            "company": "EasyPay Finance"},
                "agent_persona": {"compliance_level": level, "style": style}}
        turns = [{"role": "assistant" if i % 2 == 0 else "user", "content": x}
                 for i, x in enumerate(lines)]
        return {"record_type": "synthetic_conversation",
                "conversation_id": call_id, "conversation": turns,
                "source_metadata": json.dumps(meta)}

    rows = [
        row("a", "aggressive", "low",
            ["Pay now.", "No.", "Pay or face consequences."]),
        row("b", "professional", "high",
            ["Hello, your EMI of Rs 8000 is pending.", "Okay.",
             "Thank you."]),
    ]
    path = tmp_path / "data.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    result = run_external(path, policy)
    assert result["low/aggressive"]["flagged"] == 1
    assert result["high/professional"]["flagged"] == 0
