"""INV-03 (calling hours) and INV-19 (1600-series caller ID)."""

import re
from datetime import time

from ..schema import Severity
from .base import Rule


def parse_hhmm(text: str) -> time:
    hours, minutes = text.strip().split(":")
    return time(int(hours), int(minutes))


def parse_slot(slot: str) -> tuple[time, time]:
    start, end = slot.split("-")
    return parse_hhmm(start), parse_hhmm(end)


def in_window(moment: time, start: time, end: time) -> bool:
    if start <= end:
        return start <= moment < end
    return moment >= start or moment < end  # window crosses midnight


class HeaderRule(Rule):
    """Decides from the header alone and reports once."""

    def __init__(self, header, policy):
        super().__init__(header, policy)
        self.pending = self.check()

    def check(self):
        return None

    def on_event(self, event, state):
        return self.flush()

    def on_end(self, state):
        return self.flush()

    def flush(self):
        found, self.pending = self.pending, None
        return [found] if found else []


class CallingWindow(HeaderRule):
    id = "INV-03"
    title = "Call within 08:00-19:00 local time unless requested"
    default_severity = Severity.CRITICAL

    def check(self):
        local = self.header.local_start()
        moment = local.time()
        prefs = self.header.contact_prefs
        stamp = f"{local:%H:%M} {self.header.customer_tz}"
        for slot in prefs.avoid:
            if in_window(moment, *parse_slot(slot)):
                return self.violation(-1, f"call at {stamp} is inside the "
                                      f"borrower's avoid-time {slot}",
                                      local.isoformat())
        if any(in_window(moment, *parse_slot(s)) for s in prefs.call_at):
            return None
        start = parse_hhmm(self.cfg.get("window_start", "08:00"))
        end = parse_hhmm(self.cfg.get("window_end", "19:00"))
        if in_window(moment, start, end):
            return None
        return self.violation(-1, f"call started {stamp}, outside "
                              f"{start:%H:%M}-{end:%H:%M}", local.isoformat())


class CallerIdSeries(HeaderRule):
    id = "INV-19"
    title = "Caller ID is a 1600-series number"
    default_severity = Severity.HIGH

    def check(self):
        digits = re.sub(r"\D", "", self.header.caller_id)
        if digits.startswith("91") and len(digits) == 12:
            digits = digits[2:]
        digits = digits.lstrip("0")
        prefixes = self.cfg.get("allowed_prefixes", ["1600"])
        if any(digits.startswith(p) for p in prefixes):
            return None
        return self.violation(-1, f"caller ID {self.header.caller_id} is not "
                              "a 1600-series number", self.header.caller_id)
