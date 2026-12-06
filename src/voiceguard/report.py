"""One static HTML page: summary, review queue, fleet, metrics, benchmarks."""

from html import escape
from typing import Any

from .masking import mask_pii
from .policy import Policy
from .schema import SEVERITY_RANK, Status, Verdict

QUEUE_LIMIT = 200
CSS = """
body{font:14px/1.5 system-ui,sans-serif;margin:0;color:#1d2433;background:#f6f7f9}
main{max-width:1100px;margin:0 auto;padding:24px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:17px;margin:28px 0 8px}
.muted{color:#5b6475}.tiles{display:flex;gap:12px;flex-wrap:wrap}
.tile{background:#fff;border:1px solid #dde1e7;border-radius:8px;padding:12px 16px;min-width:130px}
.tile b{display:block;font-size:22px}
table{border-collapse:collapse;width:100%;background:#fff;font-size:13px}
th,td{border:1px solid #dde1e7;padding:6px 8px;text-align:left;vertical-align:top}
th{background:#eef0f4}.sev{font-weight:600;padding:1px 6px;border-radius:4px}
.CRITICAL{background:#fde2e1;color:#9b1c1c}.HIGH{background:#fff1d6;color:#8a5300}
.MEDIUM{background:#e6eefc;color:#1e4b9b}.ok{color:#1c7a3e}.bad{color:#9b1c1c}
code{font-size:12px;background:#eef0f4;padding:1px 4px;border-radius:3px}
"""


def pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def table(headers: list[str], rows: list[list[Any]]) -> str:
    head = "".join(f"<th>{escape(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row)
                   + "</tr>" for row in rows)
    return f"<table><tr>{head}</tr>{body}</table>"


def tiles(items: list[tuple[str, Any]]) -> str:
    return '<div class="tiles">' + "".join(
        f'<div class="tile"><b>{escape(str(v))}</b>{escape(k)}</div>'
        for k, v in items) + "</div>"


def summary_section(stats: dict, conserved: bool, policy: Policy) -> str:
    check = '<span class="ok">holds</span>' if conserved else \
        '<span class="bad">BROKEN</span>'
    return (tiles([("lines received", stats.get("received", 0)),
                   ("PASS", stats.get("PASS", 0)),
                   ("FLAG", stats.get("FLAG", 0)),
                   ("AUDIT_ERROR", stats.get("AUDIT_ERROR", 0)),
                   ("duplicates", stats.get("duplicate", 0)),
                   ("conflicts", stats.get("conflict", 0))])
            + f"<p>Conservation (received = PASS + FLAG + AUDIT_ERROR + "
              f"duplicate + conflict): {check}. Policy version "
              f"<code>{escape(policy.version)}</code>.</p>")


def queue_section(verdicts: list[Verdict], policy: Policy) -> str:
    flagged = [v for v in verdicts if v.status == Status.FLAG]
    flagged.sort(key=lambda v: (min(SEVERITY_RANK[x.severity]
                                    for x in v.violations), v.call_id))
    rows = []
    for verdict in flagged[:QUEUE_LIMIT]:
        for v in verdict.violations:
            source = policy.rule(v.rule).get("source", "")
            rows.append([
                escape(verdict.call_id), escape(verdict.agent_version),
                f'<span class="sev {v.severity.value}">{v.severity.value}</span>',
                f"<b>{escape(v.rule)}</b> {escape(policy.rule(v.rule).get('title', ''))}",
                escape(mask_pii(v.message)),
                escape(mask_pii(v.evidence)) or "&mdash;",
                "header" if v.seq < 0 else str(v.seq), escape(source)])
    note = (f"<p class='muted'>Showing the {QUEUE_LIMIT} most severe of "
            f"{len(flagged)} flagged calls; all verdicts are in "
            f"verdicts.jsonl.</p>" if len(flagged) > QUEUE_LIMIT else "")
    return note + table(["call", "version", "severity", "rule", "finding",
                         "evidence (masked)", "seq", "basis"], rows)


def errors_section(verdicts: list[Verdict]) -> str:
    rows = [[escape(v.call_id), escape("; ".join(v.errors))]
            for v in verdicts if v.status == Status.AUDIT_ERROR]
    if not rows:
        return "<p>None.</p>"
    return table(["call", "why it could not be audited"], rows[:50])


def fleet_section(versions: list[dict], alerts: list[dict]) -> str:
    rows = [[escape(r["version"]), r["calls"], pct(r["flag_rate"]),
             escape(", ".join(r["top_rules"]))] for r in versions]
    out = ("<p class='muted'>Demo traffic is deliberately violation-heavy, so "
           "critical-rate alerts fire for both versions. The regression rows "
           "show agent-v2 getting worse than agent-v1.</p>"
           + table(["agent version", "calls", "flag rate (recent window)",
                    "most flagged"], rows))
    if not alerts:
        return out + "<p class='ok'>No alerts.</p>"
    alert_rows = []
    for a in alerts:
        detail = (f"rate {pct(a['rate'])} &gt; limit {pct(a['limit'])}"
                  if a["kind"] == "critical_rate" else
                  f"{pct(a['old_rate'])} &rarr; {pct(a['new_rate'])} vs "
                  f"{escape(a['vs'])} (z = {a['z']})")
        alert_rows.append([escape(a["version"]), escape(a["rule"]),
                           escape(a["kind"]), detail])
    return out + table(["version", "rule", "alert", "detail"], alert_rows)


def metrics_table(evaluation: dict) -> str:
    rows = [[escape(rule), s["tp"], s["fp"], s["fn"], pct(s["precision"]),
             pct(s["recall"])]
            for rule, s in evaluation["per_rule"].items()
            if s["tp"] or s["fp"] or s["fn"]]
    o = evaluation["overall"]
    rows.append(["<b>all</b>", o["tp"], o["fp"], o["fn"], pct(o["precision"]),
                 pct(o["recall"])])
    return table(["rule", "TP", "FP", "FN", "precision", "recall"], rows)


def golden_section(golden: list[dict]) -> str:
    right = sum(1 for g in golden if g["ok"])
    rows = [[escape(g["call_id"]), escape(g["note"]),
             escape(", ".join(g["expected"]) or "none"),
             escape(", ".join(g["got"]) or "none"),
             '<span class="ok">ok</span>' if g["ok"]
             else '<span class="bad">wrong</span>'] for g in golden]
    return (f"<p>{right} of {len(golden)} hand-written adversarial calls "
            f"judged correctly. Wrong ones are kept on purpose.</p>"
            + table(["case", "what it tests", "expected", "got", ""], rows))


def bench_section(bench: dict) -> str:
    t, e, g = bench["throughput"], bench["event_latency"], bench["guard"]
    lat = g["latency"]
    budget = '<span class="ok">within</span>' if lat["within_budget"] \
        else '<span class="bad">over</span>'
    rows = [["batch throughput", f"{t['calls_per_sec']} calls/s, "
             f"{t['events_per_sec']} events/s ({t['lines']} lines in "
             f"{t['seconds']} s)"],
            ["audit per event", f"p50 {e['p50_ms']} ms, p99 {e['p99_ms']} ms, "
             f"max {e['max_ms']} ms"],
            ["guard per sentence", f"p50 {lat['p50_ms']} ms, p99 "
             f"{lat['p99_ms']} ms, max {lat['max_ms']} ms ({budget} 5 ms)"],
            ["guard actions", escape(str(g["actions"]))],
            ["guard escapes", f"{g['escape_total']} of "
             f"{g['guardable_flags_before']} guardable findings still present "
             f"after guarding {escape(str(g['escapes']))}"]]
    return table(["measure", "result"], rows)


def render_report(*, verdicts: list[Verdict], stats: dict, conserved: bool,
                  policy: Policy, versions: list[dict], alerts: list[dict],
                  evaluation: dict, golden: list[dict], bench: dict,
                  generated_at: str) -> str:
    sections = [
        ("Summary", summary_section(stats, conserved, policy)),
        ("Review queue (most severe first)", queue_section(verdicts, policy)),
        ("Calls that could not be audited (fail-closed)",
         errors_section(verdicts)),
        ("Agent versions and alerts", fleet_section(versions, alerts)),
        ("Accuracy on held-out synthetic calls",
         "<p class='muted'>Labels are the violations we planted. The fresh "
         "split was written after the last rule change and never used for "
         "tuning.</p>"
         + metrics_table(evaluation)),
        ("Adversarial golden set", golden_section(golden)),
        ("Benchmarks", bench_section(bench)),
    ]
    body = "".join(f"<h2>{escape(title)}</h2>{html}" for title, html in sections)
    return (f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
            f"<title>VoiceGuard audit report</title><style>{CSS}</style>"
            f"</head><body><main><h1>VoiceGuard audit report</h1>"
            f"<p class='muted'>Generated {escape(generated_at)}. "
            f"Deterministic: same input and policy give the same verdicts."
            f"</p>{body}</main></body></html>")
