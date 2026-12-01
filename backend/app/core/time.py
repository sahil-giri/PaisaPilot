"""India Standard Time helpers. IST is a fixed UTC+05:30 (no daylight saving), so no tz
database is needed."""

from datetime import UTC, date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30), name="IST")
EARLIEST_TXN_DATE = date(2000, 1, 1)


def now_ist() -> datetime:
    return datetime.now(UTC).astimezone(IST)


def today_ist() -> date:
    return now_ist().date()


def month_start(d: date) -> date:
    return d.replace(day=1)


def add_months(d: date, months: int) -> date:
    """First day of the month `months` away from d's month (d is treated as its month)."""
    index = d.year * 12 + (d.month - 1) + months
    return date(index // 12, index % 12 + 1, 1)


def month_end(d: date) -> date:
    return add_months(d, 1) - timedelta(days=1)
