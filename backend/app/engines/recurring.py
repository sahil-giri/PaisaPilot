"""Recurring payments (M1): detection, bill status and amount changes. Pure and deterministic.

Detection (monthly and weekly only; quarterly and yearly payments are added manually):
1. Take income, expense and investment transactions with a merchant from the last 365 days
   and group them by base key (type + normalised merchant).
2. A merchant paid at most ~once a month is one series. A merchant paid more often is split
   into series by **schedule first** (day of month for monthly patterns, amount groups for
   weekly ones) and by **amount second**, so two subscriptions on the 5th and the 20th stay
   separate, and a price rise on one of them does not break it in two.
3. Monthly: >= 3 payments, >= 75% of gaps 27-33 days, median gap in range, last payment
   <= 50 days ago. Weekly: >= 4 payments, >= 75% of gaps 6-8 days, last <= 14 days ago.
4. confidence = 0.4 x regularity + 0.3 x amount stability + 0.3 x evidence; >= 0.60 shown.
5. A series carved out of a busy merchant (step 2) must look like a fixed charge: all
   amounts within +/-15%, or the same exact amount repeated in >= 75% of consecutive
   payments (a price step 649 -> 799 still qualifies; random food orders do not).
6. Weekly patterns in discretionary categories (food delivery, dining out, shopping...) are
   habits, not bills: they are shown only if the amount is fixed (all within +/-2%).
Nothing is saved automatically: a candidate is tracked only when the user confirms it.
"""

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise
from statistics import median_low
from typing import Literal
from uuid import UUID

from app.core.money import format_money, quantize_money, quantize_ratio
from app.engines import schedule, stats
from app.engines.analytics import TxnRecord
from app.engines.merchant import base_key, normalize_merchant, with_suffix
from app.engines.schedule import Slot, same_slot, slot_of, slot_suffix, typical_day
from app.models.enums import Frequency, RecurringKind, TxnType

ALGORITHM_VERSION = "recurring-1.1"
HISTORY_DAYS = 365
DETECTABLE_TYPES = frozenset({TxnType.EXPENSE, TxnType.INCOME, TxnType.INVESTMENT})
MIN_CONFIDENCE = Decimal("0.60")
MIN_REGULAR_SHARE = Decimal("0.75")
AMOUNT_TOLERANCE = Decimal("0.15")  # amounts within +/-15% count as "the same payment"
FIXED_AMOUNT_TOLERANCE = Decimal("0.02")
GAP_RANGE = {Frequency.MONTHLY: (27, 33), Frequency.WEEKLY: (6, 8)}
MIN_OCCURRENCES = {Frequency.MONTHLY: 3, Frequency.WEEKLY: 4}
FULL_EVIDENCE = {Frequency.MONTHLY: 6, Frequency.WEEKLY: 8}
ACTIVE_WITHIN_DAYS = {Frequency.MONTHLY: 50, Frequency.WEEKLY: 14}
# A merchant paid more than 1.25 times per active month is split into separate series.
SPLIT_THRESHOLD = Decimal("1.25")
# Split series must repeat the exact same amount in >= 75% of consecutive payments
# (unless all amounts are within +/-15%).
MIN_REPEAT_SHARE = Decimal("0.75")
# Amount change: latest vs the median of the previous (up to) 3 payments / the tracked amount.
CHANGE_MIN_RATIO = Decimal("0.05")
CHANGE_MIN_RUPEES = Decimal("10.00")
SUBSCRIPTION_SLUGS = frozenset({"subscriptions", "entertainment"})
SUBSCRIPTION_MAX = Decimal("2000.00")
WEEKLY_HABIT_SLUGS = frozenset({
    "food_delivery", "dining_out", "shopping", "entertainment", "travel", "personal_care",
    "groceries", "gifts_donations",
})  # fmt: skip
KIND_BY_SLUG = {
    "rent": RecurringKind.RENT,
    "loan_emi": RecurringKind.EMI,
    "sip_mutual_funds": RecurringKind.SIP,
    "salary": RecurringKind.SALARY,
    "insurance": RecurringKind.INSURANCE,
    "electricity": RecurringKind.BILL,
    "water_gas": RecurringKind.BILL,
    "mobile_internet": RecurringKind.BILL,
}
# Bills: an unlinked payment counts for a due date when made within this many days of it.
# Weekly payments use a tighter window so one payment can't cover two weeks.
PAID_WINDOW_DAYS = {Frequency.WEEKLY: 2}
DEFAULT_PAID_WINDOW_DAYS = 5
DUE_SOON_DAYS = 7
ALERT_LOOKBACK_DAYS = 120
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")

BillStatus = Literal["paid", "overdue", "due_soon", "scheduled"]


def paid_slack(frequency: Frequency) -> timedelta:
    return timedelta(days=PAID_WINDOW_DAYS.get(frequency, DEFAULT_PAID_WINDOW_DAYS))


@dataclass(frozen=True)
class AmountChange:
    previous: Decimal  # median of the previous (up to) 3 payments, or the tracked amount
    latest: Decimal
    change: Decimal  # latest - previous
    ratio: Decimal | None  # change / previous, 4 places

    @property
    def is_significant(self) -> bool:
        return (
            self.ratio is not None
            and abs(self.change) >= CHANGE_MIN_RUPEES
            and abs(self.ratio) >= CHANGE_MIN_RATIO
        )


def amount_change(previous: Decimal, latest: Decimal) -> AmountChange:
    change = quantize_money(latest - previous)
    return AmountChange(previous, latest, change, stats.safe_ratio(change, previous))


@dataclass(frozen=True)
class TrackedPayment:
    """What the engines need from a stored recurring payment."""

    id: UUID
    name: str
    kind: RecurringKind
    txn_type: TxnType
    amount: Decimal
    frequency: Frequency
    start_date: date
    day_of_month: int | None = None
    end_date: date | None = None
    is_active: bool = True
    merchant: str | None = None
    account_id: UUID | None = None
    match_key: str | None = None

    @property
    def base_key(self) -> str | None:
        return base_key(self.txn_type, self.merchant)

    @property
    def slot(self) -> Slot:
        return slot_of(self.frequency, self.day_of_month, self.start_date)


def accounts_compatible(a: UUID | None, b: UUID | None) -> bool:
    return a is None or b is None or a == b


def is_same_payment(
    base_a: str | None, amount_a: Decimal, slot_a: Slot, account_a: UUID | None,
    base_b: str | None, amount_b: Decimal, slot_b: Slot, account_b: UUID | None,
) -> bool:  # fmt: skip
    """Duplicate rule (D4): same type + merchant, amount within 15%, same schedule slot and
    compatible accounts. Anything else is a separate payment."""
    return (
        base_a is not None
        and base_a == base_b
        and stats.within_tolerance(amount_a, amount_b, AMOUNT_TOLERANCE)
        and same_slot(slot_a, slot_b)
        and accounts_compatible(account_a, account_b)
    )


@dataclass(frozen=True)
class Candidate:
    match_key: str
    base_key: str
    name: str
    merchant: str
    txn_type: TxnType
    suggested_kind: RecurringKind
    frequency: Frequency
    day_of_month: int | None
    weekday: str | None
    typical_amount: Decimal
    latest_amount: Decimal
    amount_change: AmountChange | None
    occurrences: int
    first_seen: date
    last_seen: date
    next_due_date: date | None
    confidence: Decimal
    is_subscription: bool
    category_id: UUID | None
    account_id: UUID | None
    transaction_ids: tuple[UUID, ...]
    schedule_start: date  # the date a confirmed payment's schedule starts from

    @property
    def slot(self) -> Slot:
        return slot_of(self.frequency, self.day_of_month, self.schedule_start)


# ---------- detection -------------------------------------------------------------------


def _by_date(records: Iterable[TxnRecord]) -> list[TxnRecord]:
    return sorted(records, key=lambda r: (r.txn_date, str(r.id)))


def _dense(records: Sequence[TxnRecord]) -> bool:
    """Paid clearly more than once per active month."""
    months = {(r.txn_date.year, r.txn_date.month) for r in records}
    return len(records) > len(months) * SPLIT_THRESHOLD


def _amount_groups(records: Sequence[TxnRecord]) -> list[list[TxnRecord]]:
    """Groups of similar amounts: a new group starts above +15% of the group's smallest."""
    groups: list[list[TxnRecord]] = []
    for r in sorted(records, key=lambda r: (r.amount, r.txn_date, str(r.id))):
        if groups and r.amount <= groups[-1][0].amount * (1 + AMOUNT_TOLERANCE):
            groups[-1].append(r)
        else:
            groups.append([r])
    return [_by_date(g) for g in groups]


def _day_groups(records: Sequence[TxnRecord]) -> list[list[TxnRecord]]:
    """Groups of nearby days of the month (gaps of at most 3 days), wrapping at month end."""
    ordered = sorted(records, key=lambda r: (r.txn_date.day, r.txn_date, str(r.id)))
    groups: list[list[TxnRecord]] = []
    for r in ordered:
        if groups and r.txn_date.day - groups[-1][-1].txn_date.day <= schedule.DAY_SLACK:
            groups[-1].append(r)
        else:
            groups.append([r])
    if (
        len(groups) > 1
        and schedule.day_distance(groups[0][0].txn_date.day, groups[-1][-1].txn_date.day)
        <= schedule.DAY_SLACK
    ):
        groups[0] = groups.pop() + groups[0]
    return [_by_date(g) for g in groups]


def _candidate_series(group: list[TxnRecord]) -> list[tuple[list[TxnRecord], Frequency | None]]:
    """(series, frequency it may be classified as; None = either)."""
    if not _dense(group):
        return [(_by_date(group), None)]
    monthly: list[tuple[list[TxnRecord], Frequency | None]] = []
    for by_day in _day_groups(group):
        parts = _amount_groups(by_day) if _dense(by_day) else [by_day]
        monthly += [(p, Frequency.MONTHLY) for p in parts]
    weekly = [(g, Frequency.WEEKLY) for g in _amount_groups(group)]
    return monthly + weekly


def _repeat_share(amounts: Sequence[Decimal]) -> Decimal:
    """Share of consecutive payments with exactly the same amount as the one before."""
    pairs = list(pairwise(amounts))
    if not pairs:
        return stats.ZERO
    return Decimal(sum(1 for a, b in pairs if a == b)) / Decimal(len(pairs))


def _classify(dates: Sequence[date]) -> tuple[Frequency, Decimal] | None:
    gaps = [(b - a).days for a, b in pairwise(dates)]
    if not gaps:
        return None
    for frequency, (low, high) in GAP_RANGE.items():
        if len(dates) < MIN_OCCURRENCES[frequency]:
            continue
        regular = stats.share_within_range(gaps, low, high)
        if low <= median_low(gaps) <= high and regular >= MIN_REGULAR_SHARE:
            return frequency, regular
    return None


def _most_common(values: Iterable[UUID | None]) -> UUID | None:
    counts = Counter(v for v in values if v is not None)
    if not counts:
        return None
    best = max(counts.values())
    return min((v for v, n in counts.items() if n == best), key=str)


def _suggest_kind(txn_type: TxnType, slug: str | None, is_subscription: bool) -> RecurringKind:
    if is_subscription:
        return RecurringKind.SUBSCRIPTION
    if slug in KIND_BY_SLUG:
        return KIND_BY_SLUG[slug]
    if txn_type == TxnType.INVESTMENT:
        return RecurringKind.SIP
    return RecurringKind.BILL if txn_type == TxnType.EXPENSE else RecurringKind.OTHER


def detect_candidates(
    records: Iterable[TxnRecord],
    as_of: date,
    tracked: Sequence[TrackedPayment] = (),
    category_slugs: Mapping[UUID, str] | None = None,
) -> list[Candidate]:
    """Recurring-payment candidates, highest confidence first (then by key)."""
    slugs = category_slugs or {}
    since = as_of - timedelta(days=HISTORY_DAYS)
    groups: dict[str, list[TxnRecord]] = defaultdict(list)
    for r in records:
        if r.txn_type in DETECTABLE_TYPES and since <= r.txn_date <= as_of:
            key = base_key(r.txn_type, r.merchant)
            if key is not None:
                groups[key].append(r)

    found: list[Candidate] = []
    for base, group in groups.items():
        evaluated = [_evaluate(base, s, only, as_of, slugs) for s, only in _candidate_series(group)]
        mine = _unique_keys([c for c in evaluated if c is not None])
        found += [c for c in mine if not _covered(c, tracked)]
    return sorted(found, key=lambda c: (-c.confidence, c.match_key))


def _unique_keys(candidates: list[Candidate]) -> list[Candidate]:
    """One candidate for a merchant keeps the base key. Several get the schedule slot
    ("expense:netflix:d05", unchanged when the price changes) and, if two share a slot, also
    the amount, so keys never collide."""
    if len(candidates) <= 1:
        return candidates
    slotted = [replace(c, match_key=with_suffix(c.base_key, slot_suffix(c.slot)))
               for c in candidates]  # fmt: skip
    counts = Counter(c.match_key for c in slotted)
    return [
        c if counts[c.match_key] == 1
        else replace(c, match_key=with_suffix(c.match_key, format_money(c.typical_amount)))
        for c in slotted
    ]  # fmt: skip


def _covered(c: Candidate, tracked: Sequence[TrackedPayment]) -> bool:
    """Already tracked: a tracked payment with this key on the same schedule slot, or the
    same payment by the duplicate rule (series with linked transactions are dropped earlier,
    in _evaluate). A key match alone is not enough: the base key may belong to a different
    plan at the same merchant."""
    for t in tracked:
        if t.match_key == c.match_key and same_slot(t.slot, c.slot):
            return True
        for amount in (c.latest_amount, c.typical_amount):
            if is_same_payment(t.base_key, t.amount, t.slot, t.account_id,
                               c.base_key, amount, c.slot, c.account_id):  # fmt: skip
                return True
    return False


def _evaluate(
    base: str,
    series: list[TxnRecord],
    only: Frequency | None,  # set when the series was split out of a busy merchant
    as_of: date,
    slugs: Mapping[UUID, str],
) -> Candidate | None:
    if any(r.recurring_payment_id is not None for r in series):
        return None  # already linked to a tracked payment
    dates = [r.txn_date for r in series]
    classified = _classify(dates)
    if classified is None or (only is not None and classified[0] != only):
        return None
    frequency, regularity = classified
    if (as_of - dates[-1]).days > ACTIVE_WITHIN_DAYS[frequency]:
        return None  # stopped

    amounts = [r.amount for r in series]
    latest = amounts[-1]
    previous = amounts[-4:-1]
    typical = quantize_money(stats.median(previous))
    centre = stats.median(amounts)
    stability = stats.share_within(amounts, centre, AMOUNT_TOLERANCE)
    evidence = min(Decimal(len(series)) / FULL_EVIDENCE[frequency], stats.ONE)
    confidence = quantize_ratio(
        Decimal("0.4") * regularity + Decimal("0.3") * stability + Decimal("0.3") * evidence
    )
    if confidence < MIN_CONFIDENCE:
        return None
    if only is not None and stability < stats.ONE and _repeat_share(amounts) < MIN_REPEAT_SHARE:
        return None  # carved out of a busy merchant without a fixed amount: not a charge

    category_id = _most_common(r.category_id for r in series)
    slug = slugs.get(category_id) if category_id else None
    if (
        frequency == Frequency.WEEKLY
        and slug in WEEKLY_HABIT_SLUGS
        and stats.share_within(amounts, centre, FIXED_AMOUNT_TOLERANCE) < stats.ONE
    ):
        return None  # a spending habit with varying amounts, not a bill
    is_subscription = (
        slug in SUBSCRIPTION_SLUGS
        and centre <= SUBSCRIPTION_MAX
        and stats.share_within(previous, typical, Decimal(0)) == stats.ONE
    )

    if frequency == Frequency.MONTHLY:
        day_of_month = typical_day([d.day for d in dates])
        weekday_index = None
        schedule_start = dates[0]
    else:
        day_of_month = None
        counts = Counter(d.weekday() for d in dates)
        weekday_index = min(counts, key=lambda w: (-counts[w], w))
        # the latest payment on the usual weekday anchors the weekly schedule
        schedule_start = max(d for d in dates if d.weekday() == weekday_index)
    after = max(as_of, dates[-1] + timedelta(days=1))
    next_due = schedule.next_occurrence(frequency, schedule_start, day_of_month, after)
    return Candidate(
        match_key=base,
        base_key=base,
        name=series[-1].merchant or base,
        merchant=series[-1].merchant or base,
        txn_type=series[-1].txn_type,
        suggested_kind=_suggest_kind(series[-1].txn_type, slug, is_subscription),
        frequency=frequency,
        day_of_month=day_of_month,
        weekday=WEEKDAYS[weekday_index] if weekday_index is not None else None,
        typical_amount=typical,
        latest_amount=latest,
        amount_change=amount_change(typical, latest),
        occurrences=len(series),
        first_seen=dates[0],
        last_seen=dates[-1],
        next_due_date=next_due,
        confidence=confidence,
        is_subscription=is_subscription,
        category_id=category_id,
        account_id=_most_common(r.account_id for r in series),
        transaction_ids=tuple(r.id for r in series if r.id is not None),
        schedule_start=schedule_start,
    )


# ---------- matching transactions to tracked payments -----------------------------------


def _same_payee(record: TxnRecord, payment: TrackedPayment) -> bool:
    """Unlinked transaction that plausibly belongs to `payment`: same type, same normalised
    merchant (the payment must have one) and, when both are known, the same account."""
    norm = normalize_merchant(payment.merchant)
    return (
        record.recurring_payment_id is None
        and norm is not None
        and record.txn_type == payment.txn_type
        and normalize_merchant(record.merchant) == norm
        and accounts_compatible(record.account_id, payment.account_id)
    )


def _strict_match(record: TxnRecord, payment: TrackedPayment) -> bool:
    """Unlinked match strong enough to mark a bill paid: same payee AND amount within 15%."""
    return _same_payee(record, payment) and stats.within_tolerance(
        record.amount, payment.amount, AMOUNT_TOLERANCE
    )


def _shares_merchant(payment: TrackedPayment, tracked: Sequence[TrackedPayment]) -> bool:
    """Another active tracked payment has the same type and merchant."""
    return any(
        t.id != payment.id and t.is_active and t.base_key is not None
        and t.base_key == payment.base_key
        for t in tracked
    )  # fmt: skip


@dataclass(frozen=True)
class Bill:
    recurring_payment_id: UUID
    name: str
    kind: RecurringKind
    txn_type: TxnType
    due_date: date
    amount: Decimal
    amount_is_estimate: bool
    status: BillStatus
    paid_transaction_id: UUID | None


def bill_status(due_date: date, as_of: date, paid: bool) -> BillStatus:
    if paid:
        return "paid"
    if due_date < as_of:
        return "overdue"
    if (due_date - as_of).days <= DUE_SOON_DAYS:
        return "due_soon"
    return "scheduled"


def current_cycle_due(payment: TrackedPayment, as_of: date) -> date | None:
    """The payment's latest due date on or before today (the current billing cycle)."""
    return schedule.previous_occurrence(
        payment.frequency, payment.start_date, payment.day_of_month, as_of, payment.end_date
    )


def bills_history_start(tracked: Sequence[TrackedPayment], as_of: date) -> date:
    """Earliest transaction date upcoming_bills needs (for the caller's query)."""
    starts = [
        due - paid_slack(p.frequency)
        for p in tracked
        if p.is_active and (due := current_cycle_due(p, as_of)) is not None
    ]
    return min(starts, default=as_of)


def upcoming_bills(
    tracked: Sequence[TrackedPayment], records: Iterable[TxnRecord], as_of: date, days: int
) -> list[Bill]:
    """For each active payment: the current cycle's due date (the latest one on or before
    today, so an unpaid bill stays visible as overdue until the next due date) and every due
    date up to `as_of + days`, with status.

    A due date is paid only by
    (a) a transaction linked to that payment, dated from `due - 5 days` (2 for weekly) up to
        the day before the next due date and not after today (late payments count), or
    (b) an unlinked transaction with the same type, merchant and account (when both known)
        and an amount within 15% of the tracked amount, dated within 5 days (2 for weekly)
        of the due date and not after today.
    Each transaction pays at most one due date; linked transactions are preferred, then the
    closest date. Merchant alone is never enough.
    """
    pool = [r for r in records if r.id is not None and r.txn_date <= as_of]
    used: set[UUID] = set()
    window_end = as_of + timedelta(days=days)
    dues: list[tuple[date, date, TrackedPayment]] = []
    for p in tracked:
        if not p.is_active:
            continue
        first = current_cycle_due(p, as_of) or as_of
        horizon = window_end + timedelta(days=schedule.CYCLE_DAYS[p.frequency] + 1)
        dates = schedule.occurrences(
            p.frequency, p.start_date, p.day_of_month, first, horizon, p.end_date
        )
        for due, following in zip(dates, [*dates[1:], None], strict=False):
            if due <= window_end:
                linked_until = (following - timedelta(days=1)) if following else horizon
                dues.append((due, linked_until, p))
    dues.sort(key=lambda x: (x[0], x[2].name, str(x[2].id)))

    bills = []
    for due, linked_until, p in dues:
        slack = paid_slack(p.frequency)
        low = due - slack
        eligible = [
            r for r in pool
            if r.id not in used and low <= r.txn_date
            and (
                (r.recurring_payment_id == p.id and r.txn_date <= linked_until)
                or (r.txn_date <= due + slack and _strict_match(r, p))
            )
        ]  # fmt: skip
        match = min(
            eligible,
            key=lambda r: (r.recurring_payment_id != p.id, abs((r.txn_date - due).days), str(r.id)),
            default=None,
        )
        if match is not None:
            used.add(match.id)
        bills.append(
            Bill(
                recurring_payment_id=p.id,
                name=p.name,
                kind=p.kind,
                txn_type=p.txn_type,
                due_date=due,
                amount=p.amount,
                amount_is_estimate=p.kind == RecurringKind.BILL,
                status=bill_status(due, as_of, match is not None),
                paid_transaction_id=match.id if match else None,
            )
        )
    return bills


def latest_amount_change(
    payment: TrackedPayment,
    records: Iterable[TxnRecord],
    tracked: Sequence[TrackedPayment],
    as_of: date,
) -> tuple[AmountChange, TxnRecord] | None:
    """The most recent payment for a tracked item vs its tracked amount, when the difference
    is significant (>= 5% and >= Rs 10).

    Counted payments: transactions linked to it, and unlinked ones that are the ONLY plausible
    payment in a due-date window (same payee, within 5 days, 2 for weekly, of a due date in
    the last 120 days). Windows with several candidates are skipped. If another tracked
    payment shares the merchant, unlinked ones must also be within 15% of this amount. So a
    food order at the merchant of a subscription is never reported as a price rise.
    """
    records = list(records)
    linked = [r for r in records if r.recurring_payment_id == payment.id]
    strict = _shares_merchant(payment, tracked)
    slack = paid_slack(payment.frequency)
    unlinked = []
    dues = schedule.occurrences(
        payment.frequency, payment.start_date, payment.day_of_month,
        as_of - timedelta(days=ALERT_LOOKBACK_DAYS), as_of, payment.end_date,
    )  # fmt: skip
    for due in dues:
        in_window = [
            r for r in records
            if due - slack <= r.txn_date <= min(as_of, due + slack)
            and (_strict_match(r, payment) if strict else _same_payee(r, payment))
        ]  # fmt: skip
        if len(in_window) == 1:
            unlinked.append(in_window[0])
    mine = linked + unlinked
    if not mine:
        return None
    last = max(mine, key=lambda r: (r.txn_date, str(r.id)))
    change = amount_change(payment.amount, last.amount)
    return (change, last) if change.is_significant else None
