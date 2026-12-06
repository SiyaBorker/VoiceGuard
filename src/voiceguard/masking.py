"""Mask identifiers in anything we write out (SYS-8)."""

import re

from .normalise import PAN

PAN_ANY_CASE = re.compile(PAN.pattern, re.IGNORECASE)
LONG_DIGITS = re.compile(r"\d(?:[ -]?\d){5,}")
UPI_OR_EMAIL = re.compile(r"\b([a-z0-9._-])[a-z0-9._-]*@", re.IGNORECASE)


def mask_pii(text: str) -> str:
    text = PAN_ANY_CASE.sub("[PAN]", text)
    text = LONG_DIGITS.sub(mask_digits, text)
    return UPI_OR_EMAIL.sub(r"\1***@", text)


def mask_digits(match: re.Match) -> str:
    digits = re.sub(r"\D", "", match.group())
    return "X" * (len(digits) - 4) + digits[-4:]
