"""Shared Phase 2 building blocks: stats, schedule, merchant keys, INR formatting."""

from datetime import date
from decimal import Decimal as D

import pytest

from app.core.money import format_inr
from app.engines import schedule, stats
from app.engines.merchant import amount_key, base_key, key_base, normalize_merchant
from app.models.enums import Frequency, TxnType

# ---------- stats ----------------------------------------------------------------------------


def test_median_odd_even_and_empty():
    assert stats.median([D(1), D(3), D(2)]) == D(2)
    assert stats.median([D(1), D(2), D(3), D(4)]) == D("2.5")
    with pytest.raises(ValueError):
        stats.median([])


def test_mad():
    assert stats.mad([D(v) for v in (1, 1, 2, 2, 4, 6, 9)]) == D(1)


def test_share_within_and_range():
    assert stats.share_within([D(100), D(110), D(120), D(130)], D(100), D("0.15")) == D("0.5")
    assert stats.share_within([], D(100), D("0.15")) == 0
    assert stats.share_within_range([30, 31, 61, 29], 27, 33) == D("0.75")
    assert stats.within_tolerance(D("700"), D("649"), D("0.15"))
    assert not stats.within_tolerance(D("799"), D("649"), D("0.15"))


def test_linear_score_both_directions_and_clamp():
    assert stats.linear_score(D("0.15"), D(0), D("0.30")) == D("0.5")
    assert stats.linear_score(D("0.35"), D("0.50"), D("0.20")) == D("0.5")  # lower is better
    assert stats.linear_score(D("0.10"), D("0.50"), D("0.20")) == 1
    assert stats.linear_score(D("0.90"), D("0.50"), D("0.20")) == 0
    with pytest.raises(ValueError):
        stats.linear_score(D(1), D(1), D(1))


def test_coefficient_of_variation():
    assert stats.coefficient_of_variation([D(90), D(110)]) == D("0.1")
    assert stats.coefficient_of_variation([D(100), D(100)]) == 0
    assert stats.coefficient_of_variation([D(100)]) is None
    assert stats.coefficient_of_variation([D(0), D(0)]) is None


def test_safe_ratio_rounds_half_up_to_4_places():
    assert stats.safe_ratio(D(1), D(3)) == D("0.3333")
    assert stats.safe_ratio(D(2), D(3)) == D("0.6667")
    assert stats.safe_ratio(D(150), D(649)) == D("0.2311")
    assert stats.safe_ratio(D(1), D(0)) is None


@pytest.mark.parametrize(
    "amount,expected",
    [("5252.42", "5300.00"), ("5300.00", "5300.00"), ("0.01", "100.00"), ("0", "0.00")],
)
def test_round_up_to_100(amount, expected):
    assert stats.round_up_to(D(amount)) == D(expected)


# ---------- schedule -------------------------------------------------------------------------


def test_monthly_clamps_to_month_end():
    got = schedule.occurrences(
        Frequency.MONTHLY, date(2026, 1, 31), 31, date(2026, 2, 1), date(2026, 4, 30)
    )
    assert got == [date(2026, 2, 28), date(2026, 3, 31), date(2026, 4, 30)]
    leap = schedule.occurrences(
        Frequency.MONTHLY, date(2028, 1, 30), 30, date(2028, 2, 1), date(2028, 2, 29)
    )
    assert leap == [date(2028, 2, 29)]


def test_day_of_month_defaults_to_start_day():
    got = schedule.occurrences(
        Frequency.MONTHLY, date(2026, 6, 20), None, date(2026, 11, 1), date(2026, 12, 31)
    )
    assert got == [date(2026, 11, 20), date(2026, 12, 20)]


def test_quarterly_and_yearly():
    q = schedule.occurrences(
        Frequency.QUARTERLY, date(2026, 1, 15), 15, date(2026, 1, 1), date(2026, 12, 31)
    )
    assert q == [date(2026, 1, 15), date(2026, 4, 15), date(2026, 7, 15), date(2026, 10, 15)]
    y = schedule.occurrences(
        Frequency.YEARLY, date(2024, 3, 10), 10, date(2026, 1, 1), date(2027, 12, 31)
    )
    assert y == [date(2026, 3, 10), date(2027, 3, 10)]


def test_weekly_from_start_date():
    got = schedule.occurrences(
        Frequency.WEEKLY, date(2026, 11, 2), None, date(2026, 11, 10), date(2026, 11, 30)
    )
    assert got == [date(2026, 11, 16), date(2026, 11, 23), date(2026, 11, 30)]


def test_start_and_end_dates_bound_the_window():
    got = schedule.occurrences(
        Frequency.MONTHLY, date(2026, 10, 5), 5, date(2026, 1, 1), date(2027, 3, 1),
        end_date=date(2026, 12, 31),
    )  # fmt: skip
    assert got == [date(2026, 10, 5), date(2026, 11, 5), date(2026, 12, 5)]
    assert (
        schedule.occurrences(
            Frequency.MONTHLY, date(2026, 1, 5), 5, date(2026, 6, 1), date(2026, 5, 1)
        )
        == []
    )


def test_next_occurrence():
    assert schedule.next_occurrence(
        Frequency.MONTHLY, date(2026, 1, 20), 20, date(2026, 12, 2)
    ) == date(2026, 12, 20)
    assert schedule.next_occurrence(
        Frequency.MONTHLY, date(2026, 1, 20), 20, date(2026, 12, 20)
    ) == date(2026, 12, 20)
    assert (
        schedule.next_occurrence(
            Frequency.MONTHLY, date(2026, 1, 20), 20, date(2026, 12, 2), date(2026, 11, 30)
        )
        is None
    )


def test_month_elapsed_fraction():
    assert schedule.month_elapsed_fraction(date(2026, 12, 2)) == D(2) / D(31)
    assert schedule.month_elapsed_fraction(date(2026, 2, 28)) == 1


# ---------- merchant keys --------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("NETFLIX.COM*8812 3341", "netflix com"),
        ("  Swiggy  ", "swiggy"),
        ("UPI/123456789/Ravi Kumar", "upi ravi kumar"),
        ("Jio 5G", "jio 5g"),
        ("1234", None),
        ("", None),
        (None, None),
    ],
)
def test_normalize_merchant(raw, expected):
    assert normalize_merchant(raw) == expected


def test_keys():
    base = base_key(TxnType.EXPENSE, "Netflix")
    assert base == "expense:netflix"
    assert base_key(TxnType.EXPENSE, None) is None
    assert amount_key(base, D("199")) == "expense:netflix:199.00"
    assert key_base("expense:netflix:199.00") == "expense:netflix"
    assert key_base("expense:netflix") == "expense:netflix"
    long = base_key(TxnType.EXPENSE, "x" * 300)
    assert len(long) <= 160 and len(amount_key(long, D("1.00"))) <= 160


# ---------- INR display formatting -----------------------------------------------------------


@pytest.mark.parametrize(
    "value,expected",
    [
        ("120000", "₹1,20,000.00"),
        ("1234567.89", "₹12,34,567.89"),
        ("1000", "₹1,000.00"),
        ("649.5", "₹649.50"),
        ("100", "₹100.00"),
        ("-150", "-₹150.00"),
        ("0", "₹0.00"),
    ],
)
def test_format_inr(value, expected):
    assert format_inr(D(value)) == expected


# ---------- schedule slots -------------------------------------------------------------------


def test_slots_and_distance():
    monday = date(2026, 11, 2)
    assert schedule.slot_of(Frequency.WEEKLY, None, monday) == schedule.Slot(
        Frequency.WEEKLY, weekday=0
    )
    assert schedule.slot_of(Frequency.MONTHLY, None, date(2026, 1, 31)).day == 31
    assert schedule.slot_of(Frequency.YEARLY, 10, date(2026, 3, 10)).month == 3
    assert schedule.slot_of(Frequency.QUARTERLY, 15, date(2026, 4, 15)).month == 1
    assert schedule.day_distance(31, 1) == 1 and schedule.day_distance(5, 20) == 15


def test_same_slot():
    m = lambda day: schedule.slot_of(Frequency.MONTHLY, day, date(2026, 1, 1))  # noqa: E731
    assert schedule.same_slot(m(20), m(23)) and not schedule.same_slot(m(20), m(24))
    assert schedule.same_slot(m(30), m(1))  # across the month end
    q1 = schedule.slot_of(Frequency.QUARTERLY, 15, date(2026, 1, 15))
    q2 = schedule.slot_of(Frequency.QUARTERLY, 15, date(2026, 2, 15))
    assert schedule.same_slot(q1, q1) and not schedule.same_slot(q1, q2)
    assert not schedule.same_slot(m(20), schedule.slot_of(Frequency.WEEKLY, None, date.today()))


def test_slot_suffix():
    assert schedule.slot_suffix(schedule.slot_of(Frequency.MONTHLY, 5, date(2026, 1, 5))) == "d05"
    assert (
        schedule.slot_suffix(schedule.slot_of(Frequency.WEEKLY, None, date(2026, 11, 6))) == "fri"
    )
    assert schedule.slot_suffix(schedule.slot_of(Frequency.YEARLY, 10, date(2026, 3, 10))) == (
        "y03d10"
    )
    assert schedule.slot_suffix(schedule.slot_of(Frequency.QUARTERLY, 15, date(2026, 4, 15))) == (
        "q1d15"
    )


@pytest.mark.parametrize(
    "days,expected",
    [([5, 6, 4, 5], 5), ([30, 31, 1, 1, 2], 1), ([28, 29, 30], 29), ([1, 2, 3, 30, 31], 1)],
)
def test_typical_day(days, expected):
    assert schedule.typical_day(days) == expected


def test_previous_occurrence():
    assert schedule.previous_occurrence(
        Frequency.MONTHLY, date(2026, 1, 10), 10, date(2026, 12, 2)
    ) == date(2026, 11, 10)
    assert schedule.previous_occurrence(
        Frequency.MONTHLY, date(2026, 1, 10), 10, date(2026, 12, 10)
    ) == date(2026, 12, 10)
    assert (
        schedule.previous_occurrence(Frequency.MONTHLY, date(2027, 1, 10), 10, date(2026, 12, 2))
        is None
    )


def test_with_suffix_and_key_base_for_slot_keys():
    from app.engines.merchant import with_suffix

    assert with_suffix("expense:netflix", "d05") == "expense:netflix:d05"
    assert with_suffix("expense:netflix", "d20", "649.00") == "expense:netflix:d20:649.00"
    assert key_base("expense:netflix:d20:649.00") == "expense:netflix"
    assert len(with_suffix("x" * 200, "d05", "649.00")) == 160
