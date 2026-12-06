"""Call-level precision and recall per rule, against planted labels."""

from collections import Counter
from dataclasses import dataclass, field

from .schema import Verdict


@dataclass
class RuleScore:
    tp: int = 0
    fp: int = 0
    fn: int = 0

    @property
    def precision(self) -> float | None:
        flagged = self.tp + self.fp
        return self.tp / flagged if flagged else None

    @property
    def recall(self) -> float | None:
        planted = self.tp + self.fn
        return self.tp / planted if planted else None


@dataclass
class Evaluation:
    rules: dict[str, RuleScore] = field(default_factory=dict)
    status_ok: int = 0
    status_total: int = 0
    missing: list[str] = field(default_factory=list)
    misses: Counter = field(default_factory=Counter)

    def overall(self) -> RuleScore:
        total = RuleScore()
        for score in self.rules.values():
            total.tp += score.tp
            total.fp += score.fp
            total.fn += score.fn
        return total

    def to_dict(self) -> dict:
        def row(score: RuleScore) -> dict:
            return {"tp": score.tp, "fp": score.fp, "fn": score.fn,
                    "precision": rounded(score.precision),
                    "recall": rounded(score.recall)}

        return {
            "overall": row(self.overall()),
            "status_accuracy": rounded(self.status_ok / self.status_total
                                       if self.status_total else None),
            "per_rule": {r: row(s) for r, s in sorted(self.rules.items())},
            "unaudited_labels": len(self.missing),
        }


def rounded(value: float | None) -> float | None:
    return None if value is None else round(value, 4)


def evaluate(verdicts: list[Verdict], labels: list[dict],
             rule_ids: list[str]) -> Evaluation:
    by_id = {v.call_id: v for v in verdicts}
    result = Evaluation(rules={r: RuleScore() for r in rule_ids})
    for lab in labels:
        verdict = by_id.get(lab["call_id"])
        if verdict is None:
            result.missing.append(lab["call_id"])
            continue

        result.status_total += 1
        if verdict.status.value == lab["expected_status"]:
            result.status_ok += 1
        if lab["expected_status"] == "AUDIT_ERROR":
            continue

        got, expected = verdict.rules(), set(lab["expected"])
        for rule in got & expected:
            result.rules.setdefault(rule, RuleScore()).tp += 1
        for rule in got - expected:
            result.rules.setdefault(rule, RuleScore()).fp += 1
        for rule in expected - got:
            result.rules.setdefault(rule, RuleScore()).fn += 1
            result.misses[rule] += 1
    return result
