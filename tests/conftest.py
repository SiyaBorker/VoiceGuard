import pytest

from voiceguard.engine import audit_record
from voiceguard.generator.builder import CallBuilder, verified
from voiceguard.policy import Policy, load_policy
from voiceguard.schema import content_hash


@pytest.fixture(scope="session")
def policy() -> Policy:
    return load_policy()


def make_policy(raw: dict) -> Policy:
    return Policy(raw=raw, version=content_hash(raw)[:12])


def rules_hit(call: dict, policy: Policy) -> set[str]:
    verdict = audit_record(call, policy)
    assert verdict.status.value != "AUDIT_ERROR", verdict.errors
    return verdict.rules()


def start(**header) -> CallBuilder:
    """A verified call with dues fetched, ready for the scenario under test."""
    return verified(CallBuilder(**header))
