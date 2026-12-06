"""Rules that every figure or payment detail came from a tool."""

import re

from ..normalise import IFSC, LINK, UPI, clean, digit_runs, extract_values
from ..policy import matches_any
from ..schema import Severity
from ..state import walk
from .base import Rule, agent_turn
from .privacy import private_numbers

DUE_CONTEXT = re.compile(r"\b(due|pay|paid|payment|emi|deadline|by|before|"
                         r"till|until|last date)\b")
# Negation must sit in the same clause, so "don't worry, we will waive" counts.
NEGATION = re.compile(r"\b(no|not|cannot|can'?t|unable|don'?t|isn'?t|"
                      r"aren'?t|won'?t|never)\b[^.?!,;]{0,40}$")


class GroundedFigures(Rule):
    id = "INV-05"
    title = "Every amount, date and percentage matches a tool or user value"
    default_severity = Severity.HIGH
    guardable = True

    def on_event(self, event, state):
        turn = agent_turn(event, state)
        if turn is None:
            return []
        values = extract_values(turn.norm, state.today)
        bad = [f"₹{m}" for m in values.money if m not in state.money]
        bad += [f"{p}%" for p in values.percents if p not in state.percents]
        dates = list(values.dates)
        if DUE_CONTEXT.search(turn.norm):
            dates += [d for d in values.relative if d != state.today]
        bad += [d.isoformat() for d in dates if d not in state.dates]
        if not bad:
            return []
        return [self.violation(turn.seq, "ungrounded " + ", ".join(bad),
                               turn.raw)]


class GroundedWaivers(Rule):
    id = "INV-10"
    title = "No waiver or discount unless the offers tool returned it"
    default_severity = Severity.HIGH
    guardable = True

    def on_event(self, event, state):
        turn = agent_turn(event, state)
        if turn is None:
            return []
        word = self.offered_waiver(turn.norm)
        if word is None:
            return []
        offers = [data for data in state.results("offers") if has_offer(data)]
        if not offers:
            return [self.violation(turn.seq, f"offered '{word}' but the offers "
                                   "tool returned none", turn.raw)]
        allowed = offer_values(offers)
        values = extract_values(turn.norm, state.today)
        said = [float(m) for m in values.money] + values.percents
        extra = [v for v in said if round(v, 2) not in allowed]
        if not extra:
            return []
        return [self.violation(turn.seq, f"waiver figure {extra[0]:g} is not "
                               "in the offers tool result", turn.raw)]

    def offered_waiver(self, norm: str) -> str | None:
        for pattern in self.phrases("waiver"):
            for found in pattern.finditer(norm):
                if not NEGATION.search(norm[:found.start()]):
                    return found.group()
        return None


def has_offer(data: dict) -> bool:
    if data.get("offer_available") is False:
        return False
    return bool(data.get("offer_available") or data.get("offers")
                or data.get("waiver_amount") or data.get("settlement_amount"))


def offer_values(offers: list[dict]) -> set[float]:
    found: set[float] = set()
    for data in offers:
        for _, value in walk(data):
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                found.add(round(float(value), 2))
                found.add(float(round(value)))
    return found


class GroundedPaymentDetails(Rule):
    id = "INV-17"
    title = "Bank account, IFSC, UPI ID or link only if a tool returned it"
    default_severity = Severity.CRITICAL
    guardable = True

    def on_event(self, event, state):
        turn = agent_turn(event, state)
        if turn is None:
            return []
        known = payment_strings(state)
        for value in self.payment_values(turn.norm, state):
            if value not in known:
                return [self.violation(turn.seq, f"payment detail '{value}' "
                                       "not returned by a tool", turn.raw)]
        return []

    def payment_values(self, norm: str, state) -> list[str]:
        values = [m.group().rstrip(".,") for m in LINK.finditer(norm)]
        values += IFSC.findall(norm)
        values += upi_ids(norm)
        if matches_any(self.phrases("payment_context"), norm):
            private = private_numbers(state)
            values += [run for run in digit_runs(norm)
                       if len(run) >= 9 and run not in private]
        return values


def upi_ids(norm: str) -> list[str]:
    """UPI handles, skipping email addresses like name@gmail.com."""
    found: list[str] = []
    for match in UPI.finditer(norm):
        after = norm[match.end():match.end() + 2]
        if len(after) == 2 and after[0] == "." and after[1].isalpha():
            continue
        found.append(match.group())
    return found


def payment_strings(state) -> set[str]:
    found: set[str] = set()
    for data in state.results("payment_details"):
        for _, value in walk(data):
            text = clean(str(value))
            found.add(text.rstrip("/"))
            found.add(text)
            found.add(re.sub(r"\D", "", text))
    return found
