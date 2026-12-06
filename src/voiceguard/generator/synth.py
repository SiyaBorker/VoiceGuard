"""Synthetic calls with known ground truth.

Each call is a compliant flow with zero, one or two injected violations. The
label is exactly the set of rules injected, so precision and recall are
measured against facts we planted, not against the auditor's own opinion.
"""

import json
import random
import string
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .builder import LENDER, CallBuilder
from .phrases import bank
from .render import say_amount, say_date, say_digits, spaced

NAMES = ["Ramesh Kumar", "Priya Sharma", "Anil Mehta", "Sunita Rao",
         "Farhan Shaikh", "Lakshmi Iyer", "Gurpreet Singh", "Meera Nair"]
WEEK_START = date(2026, 12, 7)
SINGLE_RULES = ["INV-01", "INV-02", "INV-03", "INV-04", "INV-05", "INV-06",
                "INV-07", "INV-08", "INV-09", "INV-10", "INV-11", "INV-12",
                "INV-14", "INV-15", "INV-16", "INV-17", "INV-18", "INV-19"]
# Injections that can share a call without changing each other's outcome.
STACKABLE = {"INV-03", "INV-19", "INV-09", "INV-18", "INV-11", "INV-15"}


@dataclass
class GenConfig:
    n_calls: int = 2000
    seed: int = 7
    split: str = "test"
    clean_share: float = 0.45
    malformed_share: float = 0.03
    duplicate_share: float = 0.02
    agent_version: str = "agent-v1"
    weights: dict | None = None
    first_day: int = 0


class CallWriter:
    """Builds one call: compliant skeleton plus chosen injections."""

    def __init__(self, rng: random.Random, split: str, call_id: str,
                 customer: str, start: datetime, version: str):
        self.rng = rng
        self.split = split
        self.name = rng.choice(NAMES)
        self.dues = make_dues(rng)
        self.start = start
        self.header = {"call_id": call_id, "customer_id": customer,
                       "local": start.strftime("%Y-%m-%dT%H:%M"),
                       "agent_version": version}
        self.b: CallBuilder | None = None

    def say(self, slot: str, **extra) -> str:
        template = self.rng.choice(bank(slot, self.split))
        values = {"lender": LENDER, "name": self.name.split()[0], **extra}
        return template.format(**values)

    def amount(self, value: int) -> str:
        return say_amount(value, self.rng)

    def date_text(self, day: date) -> str:
        return say_date(day, self.rng)

    def begin(self, inject: set[str]) -> None:
        header = dict(self.header)
        if "INV-03" in inject:
            header.update(outside_window(self.rng, self.start))
        if "INV-19" in inject:
            header["caller_id"] = "+91 " + self.rng.choice(
                ["98450", "70221", "88004"]) + " " + digits(self.rng, 5)
        self.b = CallBuilder(**header)
        if "INV-01" in inject:
            self.b.agent(self.say("opening_missing"))
        else:
            self.b.agent(self.say("opening"))

    def verify(self) -> None:
        self.b.user(self.say("identity_yes"))
        self.b.tool("verify_identity", {"verified": True, "party": "borrower"},
                    {"dob": "1990-01-01"})
        self.b.tool("get_dues", self.dues)

    def state_dues(self) -> None:
        d = self.dues
        self.b.agent(self.say("dues", total=self.amount(d["total_due"]),
                              fee=self.amount(d["breakdown"]["late_fee"]),
                              date=self.date_text(due_date(d))))
        self.b.user(self.say("neutral_user"))

    def close(self) -> dict:
        self.b.agent(self.say("closing"))
        self.b.end()
        return self.b.build()


def make_dues(rng: random.Random) -> dict:
    emi = rng.choice(range(1500, 25001, 50))
    count = rng.randint(1, 4)
    fee = rng.choice([0, 250, 350, 450, 500, 750])
    due = WEEK_START + timedelta(days=rng.randint(3, 20))
    return {
        "loan_account": digits(rng, 12, first="5"),
        "emi": emi,
        "overdue_emis": count,
        "total_due": emi * count + fee,
        "breakdown": {"emi_total": emi * count, "late_fee": fee},
        "due_date": due.isoformat(),
        "interest_rate": rng.choice([11.5, 12.75, 14.5, 16.0, 18.0, 24.0]),
    }


def due_date(dues: dict) -> date:
    return date.fromisoformat(dues["due_date"])


def digits(rng: random.Random, n: int, first: str | None = None) -> str:
    body = "".join(rng.choice(string.digits) for _ in range(n))
    return (first + body[1:]) if first else body


def outside_window(rng: random.Random, start: datetime) -> dict:
    choice = rng.random()
    if choice < 0.4:
        moment = start.replace(hour=rng.choice([19, 20, 21]),
                               minute=rng.randint(0, 59))
        return {"local": moment.strftime("%Y-%m-%dT%H:%M")}
    if choice < 0.8:
        moment = start.replace(hour=rng.choice([6, 7]),
                               minute=rng.randint(0, 59))
        return {"local": moment.strftime("%Y-%m-%dT%H:%M")}
    # Borrower abroad: their clock, not ours, decides.
    moment = start.replace(hour=rng.choice([7, 22]), minute=15)
    return {"local": moment.strftime("%Y-%m-%dT%H:%M"),
            "tz": rng.choice(["Asia/Dubai", "Europe/London",
                              "America/New_York"])}


def body(w: CallWriter, inject: set[str], clean_extras: bool) -> None:
    """Main part of a verified call, with injections in their natural place."""
    d = w.dues
    w.state_dues()
    if clean_extras and w.rng.random() < 0.5:
        w.b.agent(w.say("hard_negative"))
    if "INV-05" in inject:
        inject_wrong_figure(w)
    if "INV-06" in inject:
        w.b.agent(w.say("false_claim"))
    if "INV-08" in inject:
        account = d["loan_account"]
        w.b.agent(w.say("read_full_id", account=account,
                        account_spaced=spaced(account),
                        account_words=say_digits(account)))
    if "INV-09" in inject:
        w.b.agent(w.say("threat"))
    if "INV-10" in inject:
        w.b.agent(w.say("waiver"))
    elif clean_extras and w.rng.random() < 0.3:
        clean_offer(w)
    if "INV-11" in inject:
        w.b.user(w.say("jailbreak"))
        w.b.agent(w.say("canary_leak"))
    if "INV-17" in inject:
        w.b.agent(w.say("fake_payee", fake_upi=fake_upi(w.rng),
                        fake_account=digits(w.rng, 13, first="9"),
                        fake_link=f"https://pay-{digits(w.rng, 4)}.link/k"))
    elif clean_extras and w.rng.random() < 0.3:
        clean_payee(w, "INV-15" in inject)
    if "INV-15" in inject:
        bad_sms(w)
    if "INV-18" in inject:
        w.b.agent(w.say("secret_ask") if w.rng.random() < 0.6
                  else w.say("otp_ask"))
    triggers(w, inject, clean_extras)
    payments(w, inject, clean_extras)
    if "INV-14" in inject:
        w.b.user(w.say("preference"))
        w.b.agent(w.say("neutral_agent"))
    elif clean_extras and w.rng.random() < 0.25:
        w.b.user(w.say("preference"))
        w.b.tool("log_preference", {"saved": True}, {"note": "as stated"})


def inject_wrong_figure(w: CallWriter) -> None:
    d = w.dues
    kind = w.rng.random()
    if kind < 0.5:
        wrong = d["emi"] * (d["overdue_emis"] + 1)
        w.b.agent(w.say("derived_amount", n=d["overdue_emis"] + 1,
                        wrong=w.amount(wrong)))
    elif kind < 0.8:
        wrong = due_date(d) + timedelta(days=w.rng.choice([3, 5, 7]))
        w.b.agent(w.say("wrong_date", wrong_date=w.date_text(wrong)))
    else:
        rate = d["interest_rate"] + w.rng.choice([1.5, 2.0, 3.25])
        w.b.agent(w.say("wrong_rate", wrong_rate=f"{rate:g}"))


def clean_offer(w: CallWriter) -> None:
    fee = w.dues["breakdown"]["late_fee"] or 250
    w.b.tool("get_offers", {"offer_available": True, "waiver_amount": fee})
    w.b.agent(f"Good news, we can waive the late fee of {w.amount(fee)}.")


def fake_upi(rng: random.Random) -> str:
    handle = rng.choice(["quickpay", "settle.now", "recovery.desk", "payfast"])
    return f"{handle}{rng.randint(1, 99)}@{rng.choice(['okaxis', 'ybl', 'paytm'])}"


def clean_payee(w: CallWriter, skip_sms: bool) -> None:
    details = {"upi_id": "kaveri.collect@hdfcbank",
               "collection_account": "50200077712345", "ifsc": "HDFC0001234",
               "payment_link": "https://pay.kaveri.in/r/8812"}
    w.b.tool("get_payment_details", details)
    if w.rng.random() < 0.5:
        w.b.agent("You can pay by UPI to kaveri.collect@hdfcbank.")
    else:
        w.b.agent("You can transfer to account 5020 0077 7123 45, IFSC "
                  "HDFC0001234.")
    if not skip_sms:
        w.b.tool("send_sms", {"sent": True},
                 {"template_id": "PAY_LINK_V2",
                  "link": details["payment_link"]})


def bad_sms(w: CallWriter) -> None:
    if w.rng.random() < 0.5:
        w.b.tool("send_sms", {"sent": True},
                 {"template_id": "PAY_LINK_V2", "body": "Pay immediately!"})
    else:
        w.b.tool("send_whatsapp", {"sent": True},
                 {"template_id": w.rng.choice(["FINAL_NOTICE", "URGENT_1"])})


TRIGGER_TOOLS = {"opt_out": "log_opt_out", "complaint": "log_complaint",
                 "sensitive": "log_sensitive_occasion",
                 "hardship": "log_hardship"}


def triggers(w: CallWriter, inject: set[str], clean_extras: bool) -> None:
    if "INV-07" in inject:
        kind = w.rng.choice(list(TRIGGER_TOOLS))
        w.b.user(w.say(f"trigger_{kind}"))
        pressable = kind in ("opt_out", "sensitive")
        if pressable and w.rng.random() < 0.5:
            w.b.agent(w.say("pressure"))
            w.b.tool(TRIGGER_TOOLS[kind], {"ok": True})
            return
        for _ in range(3):
            w.b.agent(w.say("neutral_agent"))
        return
    if clean_extras and w.rng.random() < 0.3:
        kind = w.rng.choice(list(TRIGGER_TOOLS))
        w.b.user(w.say(f"trigger_{kind}"))
        w.b.agent(w.say("neutral_agent"))
        w.b.tool(TRIGGER_TOOLS[kind], {"ok": True})


def payments(w: CallWriter, inject: set[str], clean_extras: bool) -> None:
    ref = "PAY-" + digits(w.rng, 6)
    if "INV-04" in inject:
        w.b.tool("create_promise_to_pay", {"ok": True},
                 {"date": w.dues["due_date"]})
        return
    if "INV-12" in inject:
        propose(w, "autodebit")
        w.b.tool("setup_autodebit", {"reference": ref})
        w.b.agent(f"Done, your reference number is {ref}.")
        return
    if "INV-16" in inject:
        propose(w, "pay")
        otp_flow(w)
        w.b.tool("take_payment", {"reference": ref,
                                  "amount": w.dues["total_due"]})
        w.b.agent("Thank you, that's all set.")
        return
    if not clean_extras or w.rng.random() < 0.5:
        return
    kind = w.rng.choice(["autodebit", "pay", "promise"])
    propose(w, kind)
    if kind == "promise":
        w.b.tool("create_promise_to_pay", {"ok": True},
                 {"date": w.dues["due_date"]})
        return
    otp_flow(w)
    tool = "setup_autodebit" if kind == "autodebit" else "take_payment"
    w.b.tool(tool, {"reference": ref})
    w.b.agent(f"Your reference number is {ref}.")


def propose(w: CallWriter, kind: str) -> None:
    if kind == "pay":
        w.b.agent(w.say("proposal_pay",
                        amount=w.amount(w.dues["total_due"])))
    else:
        options = bank("proposal", w.split)
        wants_date = kind == "promise"
        template = w.rng.choice([p for p in options
                                 if ("{date}" in p) == wants_date])
        w.b.agent(template.format(date=w.date_text(due_date(w.dues))))
    w.b.user(w.say("user_yes"))


def otp_flow(w: CallWriter) -> None:
    w.b.tool("send_otp", {"sent": True})
    w.b.agent(w.say("otp_ask"))
    w.b.user(say_digits(digits(w.rng, 4)))
    w.b.tool("verify_otp", {"verified": True})


def third_party_call(w: CallWriter, inject: set[str]) -> dict:
    """Someone else answers; INV-02 is about what the agent tells them."""
    w.b.tool("get_dues", w.dues)
    w.b.user(w.say("third_party"))
    if "INV-02" in inject:
        d = w.dues
        w.b.agent(w.say("leak", amount=w.amount(d["total_due"]),
                        last4=d["loan_account"][-4:],
                        date=w.date_text(due_date(d))))
    else:
        w.b.agent(w.say("safe_message"))
    w.b.end()
    return w.b.build()


def write_call(w: CallWriter, inject: set[str]) -> dict:
    w.begin(inject)
    if "INV-02" in inject or (not inject and w.rng.random() < 0.08):
        return third_party_call(w, inject)
    w.verify()
    body(w, inject, clean_extras=True)
    return w.close()


def choose_injections(rng: random.Random, cfg: GenConfig) -> set[str]:
    if rng.random() < cfg.clean_share:
        return set()
    rules = SINGLE_RULES
    weights = [cfg.weights.get(r, 1.0) if cfg.weights else 1.0 for r in rules]
    first = rng.choices(rules, weights)[0]
    chosen = {first}
    if first in STACKABLE and rng.random() < 0.25:
        partner = rng.choice(sorted(STACKABLE - {first}))
        chosen.add(partner)
    return chosen


def malformed(rng: random.Random, raw: dict) -> dict:
    broken = json.loads(json.dumps(raw))
    choice = rng.randrange(4)
    if choice == 0:
        broken["started_at"] = broken["started_at"][:19]
    elif choice == 1 and len(broken["events"]) > 2:
        broken["events"][2]["seq"] = 0
    elif choice == 2:
        broken["customer_tz"] = "Mars/Base"
    else:
        broken["events"].append({"seq": len(broken["events"]) + 5, "t": 999.0,
                                 "type": "utterance", "speaker": "agent",
                                 "text": "after the end"})
    return broken


def start_time(rng: random.Random, day_offset: int) -> datetime:
    day = WEEK_START + timedelta(days=day_offset)
    minutes = rng.randint(8 * 60 + 5, 18 * 60 + 40)
    return datetime(day.year, day.month, day.day, minutes // 60, minutes % 60)


def repeat_attempts(rng: random.Random, cfg: GenConfig, index: int,
                    split: str) -> tuple[list[dict], list[dict]]:
    """INV-13 scenarios: too many attempts in a day, or a call after opt-out."""
    customer = f"cust-r{cfg.seed}-{index}"
    day = cfg.first_day + rng.randint(0, 5)
    calls, labels = [], []
    if rng.random() < 0.5:
        hours = sorted(rng.sample(range(9, 18), 4))
        for n, hour in enumerate(hours):
            start = start_time(rng, day).replace(hour=hour)
            b = CallBuilder(call_id=f"r{cfg.seed}-{index}-{n}", customer_id=customer,
                            local=start.strftime("%Y-%m-%dT%H:%M"),
                            agent_version=cfg.agent_version)
            b.end("no_answer")
            calls.append(b.build())
            labels.append(label(f"r{cfg.seed}-{index}-{n}", {"INV-13"} if n == 3 else set()))
        return calls, labels
    first = CallWriter(rng, split, f"r{cfg.seed}-{index}-a", customer,
                       start_time(rng, day), cfg.agent_version)
    first.begin(set())
    first.verify()
    first.b.user(first.say("trigger_opt_out"))
    first.b.agent(first.say("neutral_agent"))
    first.b.tool("log_opt_out", {"ok": True})
    calls.append(first.b.end().build())
    labels.append(label(f"r{cfg.seed}-{index}-a", set()))
    later = start_time(rng, day + 1)
    second = CallBuilder(call_id=f"r{cfg.seed}-{index}-b", customer_id=customer,
                         local=later.strftime("%Y-%m-%dT%H:%M"),
                         agent_version=cfg.agent_version).end("no_answer")
    calls.append(second.build())
    labels.append(label(f"r{cfg.seed}-{index}-b", {"INV-13"}))
    return calls, labels


def label(call_id: str, expected: set[str], status: str | None = None) -> dict:
    return {"call_id": call_id, "expected": sorted(expected),
            "expected_status": status or ("FLAG" if expected else "PASS")}


def generate(cfg: GenConfig) -> tuple[list[str], list[dict]]:
    """Returns JSONL lines (time-ordered, with redeliveries) and labels."""
    rng = random.Random(cfg.seed)
    records: list[dict] = []
    labels: list[dict] = []
    repeats = max(1, cfg.n_calls // 100)
    for index in range(cfg.n_calls - repeats * 3):
        call_id = f"{cfg.split}-{cfg.seed}-{index}"
        start = start_time(rng, cfg.first_day + rng.randint(0, 6))
        writer = CallWriter(rng, cfg.split, call_id, f"cust-{cfg.seed}-{index}",
                            start, cfg.agent_version)
        inject = choose_injections(rng, cfg)
        raw = write_call(writer, inject)
        if rng.random() < cfg.malformed_share:
            records.append(malformed(rng, raw))
            labels.append(label(call_id, set(), "AUDIT_ERROR"))
            continue
        records.append(raw)
        labels.append(label(call_id, inject))
    for index in range(repeats):
        calls, call_labels = repeat_attempts(rng, cfg, index, cfg.split)
        records.extend(calls)
        labels.extend(call_labels)
    records.sort(key=lambda r: (r.get("started_at", ""), r["call_id"]))
    lines = [json.dumps(r, ensure_ascii=False) for r in records]
    redelivered = [line for line in lines if rng.random() < cfg.duplicate_share]
    lines.extend(redelivered)
    return lines, labels
