"""Load the policy file; its hash is stamped on every verdict."""

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .schema import content_hash

DEFAULT_POLICY = Path(__file__).resolve().parents[2] / "policies" / "default.yaml"


@dataclass(frozen=True)
class Policy:
    raw: dict[str, Any]
    version: str
    _patterns: dict = field(default_factory=dict, compare=False, repr=False)

    def rule(self, rule_id: str) -> dict[str, Any]:
        return self.raw.get("rules", {}).get(rule_id, {})

    def enabled(self, rule_id: str) -> bool:
        return bool(self.rule(rule_id).get("enabled", True))

    def tools(self, group: str) -> set[str]:
        return set(self.raw.get("tools", {}).get(group, []))

    def patterns(self, *path: str) -> list[re.Pattern]:
        """Compiled word-bounded regexes for a phrase list in the policy."""
        key = "/".join(path)
        if key not in self._patterns:
            node: Any = self.raw
            for part in path:
                node = node.get(part, {}) if isinstance(node, dict) else {}
            phrases = node if isinstance(node, list) else []
            self._patterns[key] = [compile_phrase(p) for p in phrases]
        return self._patterns[key]


def compile_phrase(phrase: str) -> re.Pattern:
    # Phrases are plain text with optional regex; matched on whole words.
    return re.compile(rf"(?<![a-z0-9])(?:{phrase})(?![a-z0-9])")


def matches_any(patterns: list[re.Pattern], text: str) -> str | None:
    for pattern in patterns:
        found = pattern.search(text)
        if found:
            return found.group()
    return None


def load_policy(path: str | Path | None = None) -> Policy:
    policy_path = Path(path) if path else DEFAULT_POLICY
    raw = yaml.safe_load(policy_path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict) or "rules" not in raw:
        raise ValueError(f"policy {policy_path} has no 'rules' section")
    return Policy(raw=raw, version=content_hash(raw)[:12])
