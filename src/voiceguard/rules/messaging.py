"""INV-15: written messages use an approved template."""

from ..schema import Severity, ToolCall
from .base import Rule


class ApprovedTemplates(Rule):
    id = "INV-15"
    title = "Written messages use an approved template"
    default_severity = Severity.HIGH

    def __init__(self, header, policy):
        super().__init__(header, policy)
        self.templates = set(policy.raw.get("approved_templates", {}))
        self.free_text = set(self.cfg.get("free_text_fields", []))

    def on_event(self, event, state):
        if not isinstance(event, ToolCall):
            return []
        if event.name not in self.policy.tools("messaging"):
            return []
        template = event.args.get("template_id")
        if template not in self.templates:
            return [self.violation(event.seq, f"{event.name} with unapproved "
                                   f"template {template!r}", event.name)]
        extra = sorted(self.free_text & set(event.args))
        if extra:
            return [self.violation(event.seq, f"{event.name} adds free text "
                                   f"in {extra[0]!r}", event.name)]
        return []
