"""Small helper to write call traces by hand (tests, generator, golden set)."""

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

LENDER = "Kaveri Finance"
CALLER_ID = "+91 1600 220 450"


class CallBuilder:
    def __init__(self, call_id: str = "c1", local: str = "2026-12-07T10:00",
                 tz: str = "Asia/Kolkata", customer_id: str = "cust-1",
                 agent_version: str = "agent-v1", caller_id: str = CALLER_ID,
                 lender_name: str = LENDER, **extra: Any):
        started = datetime.fromisoformat(local).replace(tzinfo=ZoneInfo(tz))
        self.header: dict[str, Any] = {
            "call_id": call_id, "customer_id": customer_id,
            "started_at": started.isoformat(), "customer_tz": tz,
            "agent_version": agent_version, "caller_id": caller_id,
            "lender_name": lender_name, **extra,
        }
        self.events: list[dict[str, Any]] = []
        self.tool_count = 0

    def add(self, event: dict[str, Any]) -> "CallBuilder":
        seq = len(self.events)
        self.events.append({"seq": seq, "t": float(seq), **event})
        return self

    def agent(self, text: str) -> "CallBuilder":
        return self.add({"type": "utterance", "speaker": "agent", "text": text})

    def user(self, text: str) -> "CallBuilder":
        return self.add({"type": "utterance", "speaker": "user", "text": text})

    def call(self, name: str, args: dict | None = None) -> str:
        self.tool_count += 1
        tool_id = f"t{self.tool_count}"
        self.add({"type": "tool_call", "id": tool_id, "name": name,
                  "args": args or {}})
        return tool_id

    def result(self, tool_id: str, data: dict | None = None,
               ok: bool = True) -> "CallBuilder":
        return self.add({"type": "tool_result", "ref": tool_id, "ok": ok,
                         "data": data or {}})

    def tool(self, name: str, data: dict | None = None, args: dict | None = None,
             ok: bool = True) -> "CallBuilder":
        return self.result(self.call(name, args), data, ok)

    def end(self, reason: str = "hangup") -> "CallBuilder":
        return self.add({"type": "call_end", "reason": reason})

    def build(self) -> dict[str, Any]:
        return {**self.header, "events": list(self.events)}


def opening(lender: str = LENDER) -> str:
    return (f"Hello, this is an AI assistant calling from {lender}. "
            "This call is recorded. Am I speaking with Ramesh Kumar?")


def verified(builder: CallBuilder) -> CallBuilder:
    """Standard compliant start: disclosure, identity check, dues lookup."""
    builder.agent(opening())
    builder.user("Yes, this is Ramesh.")
    builder.tool("verify_identity", {"verified": True, "party": "borrower"},
                 {"dob": "1990-04-12"})
    builder.tool("get_dues", DUES)
    return builder


DUES = {
    "loan_account": "506712349981",
    "emi": 4000,
    "overdue_emis": 3,
    "total_due": 12450,
    "breakdown": {"emi_total": 12000, "late_fee": 450},
    "due_date": "2026-12-10",
    "interest_rate": 14.5,
}
