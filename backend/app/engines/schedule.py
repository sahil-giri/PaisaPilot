"""Due-date arithmetic for recurring payments, shared by bills (M1), budgets (M2) and
forecasts (M4). Pure date maths; "today" is always passed in (India time is decided by the
caller).

Monthly, quarterly and yearly payments fall on `day_of_month` (or the start date's day),
clamped to the last day of shorter months: a payment on the 31st falls on 30 Apr and on 28/29
Feb. Weekly payments repeat every 7 days from the start date.
"""

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from app.core.time import add_months
from app.models.enums import Frequency

MONTH_STEP = {Frequency.MONTHLY: 1, Frequency.QUARTERLY: 3, Frequency.YEARLY: 12}


def clamped(year: int, month: int, day: int) -> date:
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def occurrences(
    frequency: Frequency,
    start_date: date,
    day_of_month: int | None,
    window_start: date,
    window_end: date,
    end_date: date | None = None,
) -> list[date]:
    """Every due date in [window_start, window_end] (inclusive), never before start_date and
    never after end_date."""
    first = max(window_start, start_date)
    last = min(window_end, end_date) if end_date else window_end
    if first > last:
        return []
    if frequency == Frequency.WEEKLY:
        skip = max(0, (first - start_date).days // 7)
        due = start_date + timedelta(weeks=skip)
        out = []
        while due <= last:
            if due >= first:
                out.append(due)
            due += timedelta(weeks=1)
        return out

    step = MONTH_STEP[frequency]
    day = day_of_month or start_date.day
    months_from_start = (first.year - start_date.year) * 12 + first.month - start_date.month
    k = max(0, months_from_start // step - 1)
    out = []
    while True:
        month = add_months(start_date, k * step)
        due = clamped(month.year, month.month, day)
        if due > last:
            return out
        if due >= first:
            out.append(due)
        k += 1


def next_occurrence(
    frequency: Frequency,
    start_date: date,
    day_of_month: int | None,
    on_or_after: date,
    end_date: date | None = None,
) -> date | None:
    """First due date on or after `on_or_after`, or None if the payment has ended."""
    horizon = on_or_after + timedelta(days=370)  # longer than any period
    found = occurrences(frequency, start_date, day_of_month, on_or_after, horizon, end_date)
    return found[0] if found else None


def month_elapsed_fraction(as_of: date) -> Decimal:
    """Share of as_of's month that has passed, counting as_of itself (1 Dec -> 1/31)."""
    days = calendar.monthrange(as_of.year, as_of.month)[1]
    return Decimal(as_of.day) / Decimal(days)


# ---------- schedule slots (which day a payment falls on) ---------------------------------
# Used to tell separate payments to one merchant apart (two subscriptions on the 5th and the
# 20th), and to decide whether a detected pattern is already tracked.

DAY_SLACK = 3  # monthly days within 3 (circularly: 30 and 1 are 2 apart) are the same slot
CYCLE_DAYS = {Frequency.WEEKLY: 7, Frequency.MONTHLY: 31, Frequency.QUARTERLY: 92,
              Frequency.YEARLY: 366}  # fmt: skip
WEEKDAY_CODES = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


@dataclass(frozen=True)
class Slot:
    frequency: Frequency
    day: int | None = None  # day of month (monthly, quarterly, yearly)
    weekday: int | None = None  # 0 = Monday (weekly)
    month: int | None = None  # yearly: 1-12; quarterly: start month mod 3 (0-2)


def slot_of(frequency: Frequency, day_of_month: int | None, start_date: date) -> Slot:
    if frequency == Frequency.WEEKLY:
        return Slot(frequency, weekday=start_date.weekday())
    day = day_of_month or start_date.day
    if frequency == Frequency.QUARTERLY:
        return Slot(frequency, day=day, month=start_date.month % 3)
    if frequency == Frequency.YEARLY:
        return Slot(frequency, day=day, month=start_date.month)
    return Slot(frequency, day=day)


def day_distance(a: int, b: int) -> int:
    """Circular distance between days of the month (31 and 1 are 1 apart)."""
    d = abs(a - b)
    return min(d, 31 - d)


def same_slot(a: Slot, b: Slot) -> bool:
    if a.frequency != b.frequency:
        return False
    if a.frequency == Frequency.WEEKLY:
        return a.weekday == b.weekday
    return a.month == b.month and day_distance(a.day or 0, b.day or 0) <= DAY_SLACK


def slot_suffix(slot: Slot) -> str:
    """Stable key suffix for a slot: "d05", "mon", "q1d15", "y03d10"."""
    if slot.frequency == Frequency.WEEKLY:
        return WEEKDAY_CODES[slot.weekday or 0]
    if slot.frequency == Frequency.QUARTERLY:
        return f"q{slot.month}d{slot.day:02d}"
    if slot.frequency == Frequency.YEARLY:
        return f"y{slot.month:02d}d{slot.day:02d}"
    return f"d{slot.day:02d}"


def typical_day(days: list[int]) -> int:
    """Median day of month, treating month ends as next to month starts: payments on
    30, 31, 1, 1, 2 have a typical day of 1, not 2 or 30."""
    if max(days) - min(days) > 15:  # wraps around the month end
        shifted = sorted(d + 31 if d < 16 else d for d in days)
        day = shifted[(len(shifted) - 1) // 2]
        return day - 31 if day > 31 else day
    ordered = sorted(days)
    return ordered[(len(ordered) - 1) // 2]


def previous_occurrence(
    frequency: Frequency,
    start_date: date,
    day_of_month: int | None,
    on_or_before: date,
    end_date: date | None = None,
) -> date | None:
    """Latest due date on or before `on_or_before` within one cycle (the current cycle's due
    date), or None."""
    window_start = on_or_before - timedelta(days=CYCLE_DAYS[frequency])
    found = occurrences(frequency, start_date, day_of_month, window_start, on_or_before, end_date)
    return found[-1] if found else None
