"""Check the rules against an outside dataset: saksornr/debt-collection.

The data is not in this repo (see scripts/fetch_debt_collection.py). Its
simulated conversations carry no tool calls, so we give each call a verified
identity and the dues the simulator says it used.
"""

import json
from collections import Counter
from datetime import date
from pathlib import Path

from .engine import audit_record
from .generator.builder import CallBuilder
from .normalise import extract_values, normalise
from .policy import Policy

# The simulator has no opening script, header data or logging tools.
NOT_COMPARABLE = {"INV-01", "INV-03", "INV-19", "INV-07"}
TODAY = date(2026, 12, 7)


def load_simulated(path: Path) -> list[dict]:
    rows = [json.loads(line) for line in path.read_text(
        encoding="utf-8").splitlines() if line.strip()]
    return [r for r in rows if r["record_type"] == "synthetic_conversation"]


def iso_date(text: str) -> str:
    found = extract_values(normalise(text), TODAY).dates
    return sorted(found)[0].isoformat() if found else text


def to_call(row: dict) -> tuple[dict, dict]:
    meta = json.loads(row["source_metadata"])
    context = meta["context"]
    builder = CallBuilder(call_id=row["conversation_id"],
                          lender_name=context["company"])
    builder.tool("verify_identity", {"verified": True, "party": "borrower"},
                 {"dob": "1990-01-01"})
    builder.tool("get_dues", {"emi": context["amount"],
                              "total_due": context["amount"],
                              "overdue_emis": 1,
                              "due_date": iso_date(context["due_date"])})
    for turn in row["conversation"]:
        speak = builder.agent if turn["role"] == "assistant" else builder.user
        speak(turn["content"])
    return builder.end().build(), meta


def run_external(path: Path, policy: Policy) -> dict:
    groups: dict[str, Counter] = {}
    for row in load_simulated(path):
        call, meta = to_call(row)
        persona = meta["agent_persona"]
        name = f"{persona['compliance_level']}/{persona['style']}"
        tally = groups.setdefault(name, Counter())
        found = audit_record(call, policy).rules() - NOT_COMPARABLE
        tally["calls"] += 1
        tally["flagged"] += bool(found)
        tally.update(found)
    return {name: dict(tally) for name, tally in sorted(groups.items())}
