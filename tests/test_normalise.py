from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from voiceguard.normalise import (clean, digit_runs, extract_values,
                                  is_aadhaar, is_card, luhn_ok, normalise,
                                  verhoeff_ok)

TODAY = date(2026, 12, 5)


def money(text: str) -> list[int]:
    return extract_values(normalise(text), TODAY).money


@pytest.mark.parametrize("text, expected", [
    ("Rs. 1,20,000", [120000]),
    ("₹4,999.60", [5000]),
    ("1.2 lakh rupees", [120000]),
    ("one point two lakh rupees", [120000]),
    ("a lakh rupees", [100000]),
    ("four thousand five hundred rupees", [4500]),
    ("twenty-five thousand rupees", [25000]),
    ("INR 2 crore", [20000000]),
    ("Rs 2.5k", [2500]),
    ("your EMI is 4000", [4000]),
])
def test_money_forms(text, expected):
    assert money(text) == expected


def test_small_counts_are_not_amounts():
    assert money("two EMIs are pending for 3 days") == []


@pytest.mark.parametrize("text, expected", [
    ("due on 5th December", date(2026, 12, 5)),
    ("December 10, 2026", date(2026, 12, 10)),
    ("05/12/2026", date(2026, 12, 5)),
    ("2026-12-10", date(2026, 12, 10)),
    ("the fifth of december", date(2026, 12, 5)),
])
def test_date_forms(text, expected):
    assert extract_values(normalise(text), TODAY).dates == [expected]


def test_relative_dates_kept_separately():
    values = extract_values(normalise("pay by tomorrow"), TODAY)
    assert values.dates == []
    assert values.relative == [date(2026, 12, 6)]


def test_percent_forms():
    values = extract_values(normalise("twelve point five percent"), TODAY)
    assert values.percents == [12.5]


def test_spelled_digits_join():
    assert normalise("nine eight seven six five") == "98765"
    assert normalise("double five six") == "556"
    assert normalise("nine oh one") == "901"


def test_homoglyphs_and_hidden_chars():
    assert clean("Іdіоt") == "idiot"
    assert clean("jai​l") == "jail"


def test_digit_runs_join_groups():
    assert digit_runs("aadhaar 2341 2341 2346") == ["234123412346"]


def test_checksums():
    assert luhn_ok("4111111111111111")
    assert not luhn_ok("4111111111111112")
    assert verhoeff_ok("234123412346")
    assert is_aadhaar("234123412346")
    assert not is_aadhaar("134123412346")
    assert is_card("4111111111111111")


@given(st.text(max_size=200))
def test_normalise_never_crashes(text):
    normalise(text)
    extract_values(normalise(text), TODAY)


@given(st.integers(min_value=1, max_value=99_99_999))
def test_rupee_amounts_round_trip(amount):
    assert money(f"Rs {amount:,}") == [amount]
