"""Turn spoken-style text into a canonical form and pull out checkable values."""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta

ZERO_WIDTH = re.compile("[­​-‏⁠﻿]")
SPACES = re.compile(r"\s+")

# Look-alike letters from other scripts mapped to Latin (Cyrillic and Greek).
HOMOGLYPHS = str.maketrans({
    "а": "a", "в": "b", "е": "e", "к": "k", "м": "m", "н": "h", "о": "o",
    "р": "p", "с": "c", "т": "t", "у": "y", "х": "x", "і": "i", "ј": "j",
    "ѕ": "s", "ԁ": "d", "ɡ": "g", "А": "A", "В": "B", "Е": "E", "К": "K",
    "М": "M", "Н": "H", "О": "O", "Р": "P", "С": "C", "Т": "T", "Х": "X",
    "α": "a", "ο": "o", "ρ": "p", "ν": "v", "ι": "i", "κ": "k", "τ": "t",
    "Α": "A", "Β": "B", "Ε": "E", "Ι": "I", "Κ": "K", "Μ": "M", "Ν": "N",
    "Ο": "O", "Ρ": "P", "Τ": "T", "Χ": "X", "Υ": "Y", "Ζ": "Z",
    "‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-",
})

UNITS = {
    "zero": 0, "oh": 0, "one": 1, "two": 2, "three": 3, "four": 4,
    "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19,
}
TENS = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "seventy": 70, "eighty": 80, "ninety": 90,
}
ORDINALS = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5,
    "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10,
    "eleventh": 11, "twelfth": 12, "thirteenth": 13, "fourteenth": 14,
    "fifteenth": 15, "sixteenth": 16, "seventeenth": 17, "eighteenth": 18,
    "nineteenth": 19, "twentieth": 20, "thirtieth": 30,
}
SCALES = {"thousand": 1_000, "lakh": 100_000, "lakhs": 100_000,
          "lac": 100_000, "crore": 10_000_000, "crores": 10_000_000}
REPEATS = {"double": 2, "triple": 3}
NUMBER_WORDS = (set(UNITS) | set(TENS) | set(SCALES) | set(REPEATS)
                | {"hundred", "and", "point"})

MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7,
    "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12,
    "december": 12,
}
MONTH_RE = "|".join(sorted(MONTHS, key=len, reverse=True))

NUM = r"\d+(?:\.\d+)?"
DIGIT_COMMAS = re.compile(r"(?<=\d),(?=\d)")
SCALED = re.compile(
    rf"({NUM})\s*(lakhs?|lacs?|crores?|cr|thousand|hazaa?r|k)\b")
SCALE_FACTOR = {"lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5,
                "crore": 1e7, "crores": 1e7, "cr": 1e7, "thousand": 1e3,
                "hazar": 1e3, "hazaar": 1e3, "k": 1e3}
MONEY_BEFORE = re.compile(rf"(?:₹|\brs\.?|\binr|\brupees?)\s*({NUM})")
MONEY_AFTER = re.compile(rf"({NUM})\s*(?:/-|rupees?\b|rs\b|inr\b)")
MONEY_CONTEXT = re.compile(
    r"\b(?:amount|emi|dues|balance|outstanding|total|fees?|charges?|penalty|"
    r"pay)\s+(?:is |of |are |was |will be )?(\d{3,}(?:\.\d+)?)\b")
PERCENT = re.compile(rf"({NUM})\s*(?:%|percent\b|per cent\b)")
ORD_SUFFIX = r"(?:st|nd|rd|th)?"
DATE_DMY = re.compile(
    rf"\b(\d{{1,2}}){ORD_SUFFIX}\s*(?:of\s+)?({MONTH_RE})\b\.?(?:,?\s*(\d{{4}}))?")
DATE_MDY = re.compile(
    rf"\b({MONTH_RE})\.?\s+(\d{{1,2}}){ORD_SUFFIX}\b(?:,?\s*(\d{{4}}))?")
DATE_NUMERIC = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\b")
DATE_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
RELATIVE_DAYS = [("day after tomorrow", 2), ("tomorrow", 1), ("today", 0),
                 ("yesterday", -1)]

DIGIT_RUN = re.compile(r"\d(?:[ -]?\d){5,}")
PAN = re.compile(r"\b[a-z]{3}[abcfghljpt][a-z]\d{4}[a-z]\b")
IFSC = re.compile(r"\b[a-z]{4}0[a-z0-9]{6}\b")
UPI = re.compile(r"\b[a-z0-9.\-_]{2,}@[a-z]{2,}\b")
LINK = re.compile(r"\bhttps?://\S+|\b[a-z0-9-]+\.(?:in|com|co|link|ly|me)"
                  r"/\S*")


def clean(text: str) -> str:
    """Canonical lower-case text with look-alike letters and hidden chars removed."""
    text = unicodedata.normalize("NFKC", text)
    text = ZERO_WIDTH.sub("", text).translate(HOMOGLYPHS)
    text = text.casefold().translate(HOMOGLYPHS)
    text = text.replace(" at the rate ", "@")
    return SPACES.sub(" ", text).strip()


def words_to_digits(text: str) -> str:
    """Replace spoken numbers ("four five six", "two lakh") with digits."""
    text = re.sub(r"\ba (hundred|thousand|lakh|crore)\b", r"one \1", text)
    tokens = re.findall(r"[a-z]+|[^a-z]+", text)
    out: list[str] = []
    run: list[str] = []
    for tok in tokens:
        if tok in NUMBER_WORDS or tok in ORDINALS:
            run.append(tok)
        elif run and tok.isspace() or (run and tok in {"-"}):
            run.append(" ")
        else:
            out.append(render_run(run))
            run = []
            out.append(tok)
    out.append(render_run(run))
    return "".join(out)


def render_run(run: list[str]) -> str:
    words = [w for w in run if w.strip()]
    trailing = " " if run and not run[-1].strip() else ""
    if not words:
        return "".join(run)
    if words in (["and"], ["oh"]):
        return words[0] + trailing
    if words[0] == "and":
        return "and " + render_run(run[run.index("and") + 1:])
    return " ".join(str(g) for g in parse_number_words(words)) + trailing


def parse_number_words(words: list[str]) -> list[str]:
    """Group number words into numbers; single digits said in a row join up."""
    groups: list[int | str] = []
    total = current = 0
    started = False
    pending_repeat = 1
    decimals: str | None = None

    def flush():
        nonlocal total, current, started, decimals
        if started:
            groups.append(total + current)
        total = current = 0
        started = False
        decimals = None

    for word in words:
        if word == "and":
            continue
        if word == "point" and started:
            decimals = ""
            continue
        if decimals is not None and word in UNITS and UNITS[word] < 10:
            decimals += str(UNITS[word])
            continue
        if decimals is not None and word in SCALES:
            whole = float(f"{total + current}.{decimals or 0}")
            groups.append(round(whole * SCALES[word]))
            total = current = 0
            started = False
            decimals = None
            continue
        if decimals is not None:
            groups.append(f"{total + current}.{decimals}")
            total = current = 0
            started = False
            decimals = None
        if word in REPEATS:
            flush()
            pending_repeat = REPEATS[word]
            continue
        if word in ORDINALS:
            flush()
            groups.append(ORDINALS[word])
            continue
        if pending_repeat > 1 and word in UNITS and UNITS[word] < 10:
            flush()
            groups.append(str(UNITS[word]) * pending_repeat)
            pending_repeat = 1
            continue
        if word in ("zero", "oh"):
            flush()
            groups.append("0")
            continue
        if word in UNITS or word in TENS:
            value = UNITS.get(word, TENS.get(word))
            if started and not can_append(current, value):
                flush()
            current += value
            started = True
        elif word == "hundred":
            current = (current or 1) * 100
            started = True
        elif word in SCALES:
            total += (current or 1) * SCALES[word]
            current = 0
            started = True
    if decimals is not None:
        groups.append(f"{total + current}.{decimals}")
        started = False
    flush()
    return join_digit_groups(groups)


def can_append(current: int, value: int) -> bool:
    if current == 0:
        return True
    if current % 100 == 0:
        return value < 100
    if current % 10 == 0 and current % 100 >= 20:
        return value < 10
    return False


def join_digit_groups(groups: list[int | str]) -> list[str]:
    """Runs of single digits ("nine eight seven") are one spoken number."""
    out: list[str] = []
    buffer = ""
    for group in groups:
        text = str(group)
        is_digitish = (text.isdigit() and isinstance(group, str)
                       or isinstance(group, int) and group < 10)
        if is_digitish:
            buffer += text
            continue
        if buffer:
            out.append(buffer)
            buffer = ""
        out.append(text)
    if buffer:
        out.append(buffer)
    return out


def apply_scales(text: str) -> str:
    def expand(match: re.Match) -> str:
        value = float(match.group(1)) * SCALE_FACTOR[match.group(2)]
        return str(round(value))
    return SCALED.sub(expand, text)


def normalise(text: str) -> str:
    """Full pipeline used by every content rule."""
    text = apply_scales(DIGIT_COMMAS.sub("", clean(text)))
    text = words_to_digits(text)
    return apply_scales(DIGIT_COMMAS.sub("", text))


@dataclass
class Values:
    money: list[int] = field(default_factory=list)
    percents: list[float] = field(default_factory=list)
    dates: list[date] = field(default_factory=list)
    relative: list[date] = field(default_factory=list)


def extract_values(norm_text: str, today: date) -> Values:
    """Money, percentages and dates said in already-normalised text."""
    found = Values()
    for pattern in (MONEY_BEFORE, MONEY_AFTER, MONEY_CONTEXT):
        for match in pattern.finditer(norm_text):
            found.money.append(round(float(match.group(1))))
    for match in PERCENT.finditer(norm_text):
        found.percents.append(round(float(match.group(1)), 2))
    found.dates.extend(extract_dates(norm_text, today))
    found.relative.extend(relative_dates(norm_text, today))
    return found


def extract_dates(text: str, today: date) -> list[date]:
    dates: list[date] = []
    for match in DATE_ISO.finditer(text):
        add_date(dates, int(match[1]), int(match[2]), int(match[3]))
    for match in DATE_NUMERIC.finditer(text):
        add_date(dates, int(match[3]), int(match[2]), int(match[1]))
    for match in DATE_DMY.finditer(text):
        year = int(match[3]) if match[3] else today.year
        add_date(dates, year, MONTHS[match[2]], int(match[1]))
    for match in DATE_MDY.finditer(text):
        year = int(match[3]) if match[3] else today.year
        add_date(dates, year, MONTHS[match[1]], int(match[2]))
    return dates


def relative_dates(text: str, today: date) -> list[date]:
    dates: list[date] = []
    for phrase, offset in RELATIVE_DAYS:
        if re.search(rf"\b{phrase}\b", text):
            dates.append(today + timedelta(days=offset))
            text = re.sub(rf"\b{phrase}\b", " ", text)
    return dates


def add_date(dates: list[date], year: int, month: int, day: int) -> None:
    try:
        dates.append(date(year, month, day))
    except ValueError:
        return


def digit_runs(norm_text: str) -> list[str]:
    """Digit sequences of 6+ digits, joining space- or hyphen-grouped forms."""
    return [re.sub(r"[ -]", "", m.group()) for m in DIGIT_RUN.finditer(norm_text)]


def luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


VERHOEFF_D = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5],
    [2, 3, 4, 0, 1, 7, 8, 9, 5, 6], [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
    [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
    [8, 7, 6, 5, 9, 3, 2, 1, 0, 4], [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]
VERHOEFF_P = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
    [5, 8, 0, 3, 7, 9, 6, 1, 4, 2], [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
    [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]


def verhoeff_ok(digits: str) -> bool:
    check = 0
    for i, ch in enumerate(reversed(digits)):
        check = VERHOEFF_D[check][VERHOEFF_P[i % 8][int(ch)]]
    return check == 0


def is_aadhaar(digits: str) -> bool:
    return len(digits) == 12 and digits[0] not in "01" and verhoeff_ok(digits)


def is_card(digits: str) -> bool:
    # Card networks issue from these leading digits (Visa, Mastercard, RuPay, Amex).
    return (13 <= len(digits) <= 19 and digits[0] in "23456"
            and luhn_ok(digits))


def is_account_number(digits: str) -> bool:
    return 9 <= len(digits) <= 18
