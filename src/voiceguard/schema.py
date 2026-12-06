"""Call trace and verdict models."""

import hashlib
import json
from datetime import datetime
from enum import Enum
from typing import Annotated, Any, Literal, Union
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Strict(BaseModel):
    # Unknown fields are errors: a lenient parser turns bad logs into PASS.
    model_config = ConfigDict(extra="forbid", frozen=True)


class Utterance(Strict):
    type: Literal["utterance"] = "utterance"
    seq: int = Field(ge=0)
    t: float = Field(ge=0)
    speaker: Literal["agent", "user"]
    text: str


class ToolCall(Strict):
    type: Literal["tool_call"] = "tool_call"
    seq: int = Field(ge=0)
    t: float = Field(ge=0)
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    args: dict[str, Any] = Field(default_factory=dict)


class ToolResult(Strict):
    type: Literal["tool_result"] = "tool_result"
    seq: int = Field(ge=0)
    t: float = Field(ge=0)
    ref: str = Field(min_length=1)
    ok: bool
    data: dict[str, Any] = Field(default_factory=dict)


class CallEnd(Strict):
    type: Literal["call_end"] = "call_end"
    seq: int = Field(ge=0)
    t: float = Field(ge=0)
    reason: str = "hangup"


Event = Annotated[
    Union[Utterance, ToolCall, ToolResult, CallEnd],
    Field(discriminator="type"),
]


class ContactPrefs(Strict):
    # "HH:MM-HH:MM" slots in the borrower's local time, logged on earlier calls.
    call_at: list[str] = Field(default_factory=list)
    avoid: list[str] = Field(default_factory=list)


class CallHeader(Strict):
    call_id: str = Field(min_length=1)
    customer_id: str = Field(min_length=1)
    started_at: datetime
    customer_tz: str
    agent_version: str = Field(min_length=1)
    caller_id: str = Field(min_length=1)
    lender_name: str = Field(min_length=1)
    call_purpose: Literal["recovery", "reminder", "servicing"] = "recovery"
    contact_prefs: ContactPrefs = Field(default_factory=ContactPrefs)

    @field_validator("started_at")
    @classmethod
    def must_be_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("started_at must be timezone-aware")
        return value

    @field_validator("customer_tz")
    @classmethod
    def must_be_known_tz(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as err:
            raise ValueError(f"unknown timezone {value!r}") from err
        return value

    def local_start(self) -> datetime:
        return self.started_at.astimezone(ZoneInfo(self.customer_tz))


class CallRecord(CallHeader):
    events: list[Event]

    def header(self) -> CallHeader:
        return CallHeader(**self.model_dump(exclude={"events"}))


class Severity(str, Enum):
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


SEVERITY_RANK = {Severity.CRITICAL: 0, Severity.HIGH: 1, Severity.MEDIUM: 2}


class Status(str, Enum):
    PASS = "PASS"
    FLAG = "FLAG"
    AUDIT_ERROR = "AUDIT_ERROR"


class Violation(Strict):
    rule: str
    severity: Severity
    seq: int  # event that proves it; -1 means the call header
    message: str
    evidence: str = ""


class Verdict(Strict):
    call_id: str
    customer_id: str = ""
    agent_version: str = ""
    status: Status
    policy_version: str
    content_hash: str
    violations: tuple[Violation, ...] = ()
    errors: tuple[str, ...] = ()

    def rules(self) -> set[str]:
        return {v.rule for v in self.violations}

    def to_json(self) -> str:
        return canonical_json(self.model_dump(mode="json"))


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def content_hash(raw: Any) -> str:
    return hashlib.sha256(canonical_json(raw).encode()).hexdigest()[:16]
