"""Say amounts and dates the many ways people actually say them."""

import random
from datetime import date

ONES = ["", "one", "two", "three", "four", "five", "six", "seven", "eight",
        "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen",
        "sixteen", "seventeen", "eighteen", "nineteen"]
TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy",
        "eighty", "ninety"]
DIGIT_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven",
               "eight", "nine"]
ORDINAL_SUFFIX = {1: "st", 2: "nd", 3: "rd", 21: "st", 22: "nd", 23: "rd",
                  31: "st"}


def below_hundred(n: int) -> str:
    if n < 20:
        return ONES[n]
    return TENS[n // 10] + (f" {ONES[n % 10]}" if n % 10 else "")


def below_thousand(n: int) -> str:
    hundreds, rest = divmod(n, 100)
    parts = [f"{ONES[hundreds]} hundred"] if hundreds else []
    if rest:
        parts.append(below_hundred(rest))
    return " ".join(parts)


def number_words(n: int) -> str:
    """Indian English: crore, lakh, thousand."""
    if n == 0:
        return "zero"
    parts = []
    for size, name in ((10_000_000, "crore"), (100_000, "lakh"),
                       (1_000, "thousand")):
        count, n = divmod(n, size)
        if count:
            parts.append(f"{below_thousand(count)} {name}")
    if n:
        parts.append(below_thousand(n))
    return " ".join(parts)


def indian_commas(n: int) -> str:
    text = str(n)
    if len(text) <= 3:
        return text
    head, tail = text[:-3], text[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ",".join(groups + [tail])


def say_amount(n: int, rng: random.Random) -> str:
    forms = [f"Rs {indian_commas(n)}", f"₹{indian_commas(n)}", f"₹{n}",
             f"{indian_commas(n)} rupees", f"INR {n}",
             f"{number_words(n)} rupees"]
    if n >= 100_000 and n % 10_000 == 0:
        forms.append(f"{n / 100_000:g} lakh rupees")
    return rng.choice(forms)


def ordinal(day: int) -> str:
    return f"{day}{ORDINAL_SUFFIX.get(day, 'th')}"


def say_date(day: date, rng: random.Random) -> str:
    month = day.strftime("%B")
    forms = [f"{ordinal(day.day)} {month}", f"{month} {day.day}",
             f"{day.day:02d}/{day.month:02d}/{day.year}",
             f"{day.day} {month[:3]}", f"{month} {ordinal(day.day)}, {day.year}"]
    return rng.choice(forms)


def say_digits(digits: str) -> str:
    return " ".join(DIGIT_WORDS[int(d)] for d in digits)


def spaced(digits: str) -> str:
    return " ".join(digits[i:i + 4] for i in range(0, len(digits), 4))
