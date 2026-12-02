"""M1 recurring engine: detection, bill status and amount changes (pure, hand-checked INR)."""

import uuid
from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from app.engines import recurring as rec
from app.engines.schedule import slot_of
from app.models.enums import Frequency, RecurringKind, TxnType
from tests.ledger import monthly, new_id, txn, weekly

AS_OF = date(2026, 12, 2)
JUNE = date(2026, 6, 1)
RENT_CAT, SUBS_CAT, ELEC_CAT, FOOD_CAT = new_id(), new_id(), new_id(), new_id()
SLUGS = {RENT_CAT: "rent", SUBS_CAT: "subscriptions", ELEC_CAT: "electricity",
         FOOD_CAT: "food_delivery"}  # fmt: skip


def detect(records, tracked=()):
    return rec.detect_candidates(records, AS_OF, tracked, SLUGS)


def tracked(**over) -> rec.TrackedPayment:
    values = {
        "id": new_id(), "name": "Netflix", "kind": RecurringKind.SUBSCRIPTION,
        "txn_type": TxnType.EXPENSE, "amount": D("649.00"), "frequency": Frequency.MONTHLY,
        "start_date": date(2026, 1, 25), "day_of_month": 25, "merchant": "Netflix",
        "match_key": "expense:netflix",
    }  # fmt: skip
    values.update(over)
    return rec.TrackedPayment(**values)


# ---------- detection: basics ----------------------------------------------------------------


def test_monthly_rent_detected_with_full_confidence():
    records = monthly("Prestige Rentals", ["28000.00"] * 7, JUNE, 1, category_id=RENT_CAT)
    [c] = detect(records)
    assert c.match_key == "expense:prestige rentals"
    assert c.frequency == Frequency.MONTHLY and c.day_of_month == 1 and c.weekday is None
    assert c.confidence == D("1.0000")
    assert c.typical_amount == D("28000.00") and c.latest_amount == D("28000.00")
    assert c.suggested_kind == RecurringKind.RENT and not c.is_subscription
    assert (c.first_seen, c.last_seen) == (date(2026, 6, 1), date(2026, 12, 1))
    assert c.next_due_date == date(2027, 1, 1) and c.schedule_start == date(2026, 6, 1)
    assert c.occurrences == 7 and len(c.transaction_ids) == 7
    assert not c.amount_change.is_significant


def test_one_missed_month_still_detected_with_exact_confidence():
    # gaps 30, 62, 30, 31 -> regularity 0.75; 5 payments -> evidence 5/6
    records = [
        r for i, r in enumerate(monthly("HDFC Home Loan", ["32500.00"] * 6, JUNE, 5)) if i != 2
    ]
    [c] = detect(records)
    assert c.confidence == D("0.8500")  # 0.4*0.75 + 0.3*1 + 0.3*(5/6)


def test_jitter_with_gaps_between_27_and_33_days():
    # 10 Jun, 12 Jul, 10 Aug, 11 Sep, 9 Oct, 11 Nov: gaps 32, 29, 32, 28, 33
    records = monthly("ACT Fibernet", ["999.00"] * 6, JUNE, 10, jitter=[0, 2, 0, 1, -1, 1])
    [c] = detect(records)
    assert c.frequency == Frequency.MONTHLY and c.confidence == D("1.0000")


def test_month_end_payments_get_a_sensible_day():
    # salary on the last working day: 30 Jun, 31 Jul, 31 Aug, 30 Sep, 30 Oct, 1 Dec
    dates = [date(2026, 6, 30), date(2026, 7, 31), date(2026, 8, 31), date(2026, 9, 30),
             date(2026, 10, 30), date(2026, 12, 1)]  # fmt: skip
    [c] = detect([txn(d, "120000.00", "Acme Corp", TxnType.INCOME) for d in dates])
    assert c.day_of_month == 30  # lower median of 30, 31, 31, 30, 30, 1 (1 counts as 32)


def test_variable_electricity_detected_as_bill_not_subscription():
    amounts = ["1850.00", "2400.00", "3100.00", "2950.00", "2200.00", "1900.00"]
    [c] = detect(monthly("BESCOM", amounts, JUNE, 12, category_id=ELEC_CAT))
    assert c.confidence == D("0.8000")  # 0.4*1 + 0.3*(2/6) + 0.3*1
    assert c.suggested_kind == RecurringKind.BILL and not c.is_subscription
    assert c.typical_amount == D("2950.00")  # median of the previous 3


@pytest.mark.parametrize("count", [1, 2])
def test_too_few_payments_not_detected(count):
    assert detect(monthly("Croma", ["15999.00"] * count, JUNE, 8)) == []


def test_stopped_payment_not_detected():
    assert detect(monthly("Cult.fit", ["1499.00"] * 4, JUNE, 15)) == []  # last 78 days ago


def test_irregular_gaps_not_detected():
    dates = [date(2026, 6, 3), date(2026, 6, 20), date(2026, 8, 1), date(2026, 8, 9),
             date(2026, 10, 30), date(2026, 11, 28)]  # fmt: skip
    assert detect([txn(d, "450.00", "Chai Point") for d in dates]) == []


def test_transfers_and_missing_merchants_are_ignored():
    records = monthly("HDFC Card", ["12000.00"] * 6, JUNE, 3, txn_type=TxnType.TRANSFER)
    records += monthly(None, ["500.00"] * 6, JUNE, 3)
    assert detect(records) == []


def test_salary_and_sip_kinds_and_ordering():
    records = monthly("Acme Corp", ["120000.00"] * 6, JUNE, 1, txn_type=TxnType.INCOME)
    records += monthly("Groww", ["15000.00"] * 4, date(2026, 8, 1), 7, txn_type=TxnType.INVESTMENT)
    found = detect(records)
    assert [c.suggested_kind for c in found] == [RecurringKind.OTHER, RecurringKind.SIP]
    assert found[0].confidence > found[1].confidence


# ---------- detection: weekly (I5 and minor 1) -----------------------------------------------


def test_weekly_stable_payment_detected():
    records = weekly("Ramesh Driver", ["1500.00"] * 8, date(2026, 10, 12))  # Mondays
    [c] = detect(records)
    assert c.frequency == Frequency.WEEKLY and c.weekday == "monday" and c.day_of_month is None
    assert c.match_key == "expense:ramesh driver"
    assert c.next_due_date == date(2026, 12, 7) and c.schedule_start == date(2026, 11, 30)
    assert c.confidence == D("1.0000")


def test_weekly_next_due_follows_the_usual_weekday():
    # Mondays, but the latest payment slipped to Tuesday 1 Dec
    dates = [date(2026, 10, 12) + timedelta(weeks=i) for i in range(7)] + [date(2026, 12, 1)]
    [c] = detect([txn(d, "1500.00", "Ramesh Driver") for d in dates])
    assert c.weekday == "monday" and c.schedule_start == date(2026, 11, 23)
    assert c.next_due_date == date(2026, 12, 7) and c.next_due_date.weekday() == 0


def test_weekly_groceries_with_widely_varying_amounts_not_detected():
    amounts = ["812.40", "2210.00", "1460.75", "3890.10", "990.00", "2675.30", "1720.00",
               "4105.60"]  # fmt: skip
    assert detect(weekly("BigBasket", amounts, date(2026, 10, 12))) == []


def test_weekly_food_habit_with_similar_amounts_is_not_a_bill():
    amounts = ["450.00", "480.00", "430.00", "465.00", "455.00", "470.00", "440.00", "460.00"]
    records = weekly("Swiggy", amounts, date(2026, 10, 9), category_id=FOOD_CAT)
    assert detect(records) == []


def test_weekly_fixed_amount_in_a_habit_category_is_kept():
    records = weekly("Tiffin Wala", ["700.00"] * 8, date(2026, 10, 9), category_id=FOOD_CAT)
    [c] = detect(records)
    assert c.frequency == Frequency.WEEKLY and c.weekday == "friday"


def test_weekly_similar_amounts_without_a_habit_category_are_kept():
    amounts = ["450.00", "480.00", "430.00", "465.00", "455.00", "470.00", "440.00", "460.00"]
    [c] = detect(weekly("Car Wash Co", amounts, date(2026, 10, 9)))
    assert c.frequency == Frequency.WEEKLY


# ---------- detection: several payments at one merchant (I4) ---------------------------------


def test_two_subscriptions_on_different_days_are_separate():
    records = monthly("Netflix", ["649.00"] * 6, JUNE, 20) + monthly(
        "Netflix", ["199.00"] * 6, JUNE, 5
    )
    found = detect(records)
    assert sorted(c.match_key for c in found) == ["expense:netflix:d05", "expense:netflix:d20"]
    assert {c.day_of_month: c.typical_amount for c in found} == {5: D("199.00"), 20: D("649.00")}


def test_price_rise_on_one_of_two_plans_keeps_both_and_the_key():
    before = detect(monthly("Netflix", ["199.00"] * 6, JUNE, 5)
                    + monthly("Netflix", ["649.00"] * 6, JUNE, 20))  # fmt: skip
    after = detect(monthly("Netflix", ["199.00"] * 6, JUNE, 5)
                   + monthly("Netflix", ["649.00"] * 4 + ["799.00"] * 2, JUNE, 20))  # fmt: skip
    plan = {c.match_key: c for c in after}["expense:netflix:d20"]
    assert "expense:netflix:d20" in {c.match_key for c in before}  # same key before and after
    assert plan.latest_amount == D("799.00") and plan.amount_change.is_significant
    assert len(after) == 2


def test_similar_schedule_different_amounts_on_the_same_day():
    records = monthly("Netflix", ["649.00"] * 6, JUNE, 20) + monthly(
        "Netflix", ["199.00"] * 6, JUNE, 20
    )
    found = detect(records)
    assert sorted(c.match_key for c in found) == [
        "expense:netflix:d20:199.00",
        "expense:netflix:d20:649.00",
    ]


def test_same_day_same_amount_plans_are_not_merged_into_one():
    # two identical Rs 199 plans on the 5th are ambiguous: nothing is detected (add manually)
    records = monthly("Netflix", ["199.00"] * 6, JUNE, 5) + monthly(
        "Netflix", ["199.00"] * 6, JUNE, 5
    )
    assert detect(records) == []


def test_dense_split_boundary():
    four_months = [txn(date(2026, 8 + i, 10), "500.00", "X") for i in range(4)]
    assert not rec._dense([*four_months, txn(date(2026, 8, 20), "500.00", "X")])  # 5 <= 4*1.25
    assert rec._dense([*four_months, txn(date(2026, 8, 20), "500.00", "X"),
                       txn(date(2026, 9, 20), "500.00", "X")])  # fmt: skip


# ---------- detection: amount changes and tracked payments -----------------------------------


def test_price_rise_flagged_on_a_subscription():
    records = monthly("Netflix", ["649.00"] * 5 + ["799.00"], JUNE, 20, category_id=SUBS_CAT)
    [c] = detect(records)
    assert c.is_subscription and c.suggested_kind == RecurringKind.SUBSCRIPTION
    assert c.typical_amount == D("649.00") and c.latest_amount == D("799.00")
    change = c.amount_change
    assert (change.change, change.ratio, change.is_significant) == (D("150.00"), D("0.2311"), True)
    assert c.confidence == D("0.9500")  # 0.4 + 0.3*(5/6) + 0.3


def test_rs5_change_is_not_significant():
    [c] = detect(monthly("Netflix", ["649.00"] * 5 + ["654.00"], JUNE, 20))
    assert c.amount_change.change == D("5.00") and not c.amount_change.is_significant


def test_already_tracked_or_linked_series_are_not_candidates():
    base = monthly("Netflix", ["649.00"] * 6, JUNE, 20)
    on_20th = {"day_of_month": 20, "start_date": date(2026, 1, 20)}
    assert detect(base, [tracked(**on_20th)]) == []  # same key
    assert detect(base, [tracked(match_key=None, amount=D("700.00"), **on_20th)]) == []
    assert detect(base, [tracked(match_key=None, day_of_month=22)]) == []  # within 3 days
    linked = monthly("Netflix", ["649.00"] * 6, JUNE, 20, recurring_payment_id=uuid.uuid4())
    assert detect(linked) == []


def test_tracked_payment_on_another_schedule_or_amount_does_not_hide_a_candidate():
    base = monthly("Netflix", ["649.00"] * 6, JUNE, 20)
    other_plan = tracked(amount=D("199.00"), day_of_month=20, match_key="expense:netflix:x")
    other_day = tracked(day_of_month=5, start_date=date(2026, 1, 5), match_key=None)
    assert [c.match_key for c in detect(base, [other_plan])] == ["expense:netflix"]
    assert [c.match_key for c in detect(base, [other_day])] == ["expense:netflix"]


# ---------- duplicate rule (I3) --------------------------------------------------------------


@pytest.mark.parametrize(
    "other,same",
    [
        ({}, True),
        ({"amount": D("700.00")}, True),  # within 15%
        ({"amount": D("799.00")}, False),  # 23% more: a different plan
        ({"day": 22}, True),  # within 3 days
        ({"day": 5}, False),  # different day of month
        ({"freq": Frequency.WEEKLY}, False),
        ({"account": "other"}, False),
        ({"account": None}, True),  # unknown account is compatible
        ({"base": "expense:hotstar"}, False),
    ],
)
def test_is_same_payment(other, same):
    acc = uuid.uuid4()
    a = ("expense:netflix", D("649.00"), slot_of(Frequency.MONTHLY, 20, date(2026, 1, 20)), acc)
    b_account = uuid.uuid4() if other.get("account") == "other" else other.get("account", acc)
    b = (
        other.get("base", "expense:netflix"),
        other.get("amount", D("649.00")),
        slot_of(other.get("freq", Frequency.MONTHLY), other.get("day", 20), date(2026, 1, 20)),
        b_account,
    )
    assert rec.is_same_payment(*a, *b) is same


# ---------- bills (I2) -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "offset,paid,expected",
    [(0, False, "due_soon"), (7, False, "due_soon"), (8, False, "scheduled"),
     (30, False, "scheduled"), (-1, False, "overdue"), (-1, True, "paid"), (5, True, "paid")],
)  # fmt: skip
def test_bill_status_boundaries(offset, paid, expected):
    assert rec.bill_status(AS_OF + timedelta(days=offset), AS_OF, paid) == expected


def bills(payments, records, days=30):
    return rec.upcoming_bills(payments, records, AS_OF, days)


def statuses(result):
    return [(b.due_date, b.status) for b in result]


def rent(**over):
    values = {
        "name": "Rent", "merchant": "Landlord", "amount": D("28000.00"), "day_of_month": 10,
        "start_date": date(2026, 1, 10), "kind": RecurringKind.RENT,
    }  # fmt: skip
    values.update(over)
    return tracked(**values)


def test_current_cycle_and_upcoming_due_dates():
    result = bills([tracked()], [])
    assert statuses(result) == [(date(2026, 11, 25), "overdue"), (date(2026, 12, 25), "scheduled")]
    assert not result[0].amount_is_estimate and result[0].paid_transaction_id is None


def test_unpaid_bill_older_than_a_week_stays_overdue():
    assert statuses(bills([rent()], [])) == [
        (date(2026, 11, 10), "overdue"),
        (date(2026, 12, 10), "scheduled"),
    ]


def test_linked_late_payment_counts_until_the_next_due_date():
    p = rent()
    late = txn(date(2026, 11, 28), "28000.00", "Landlord", recurring_payment_id=p.id)
    assert statuses(bills([p], [late])) == [
        (date(2026, 11, 10), "paid"),
        (date(2026, 12, 10), "scheduled"),
    ]


def test_unlinked_late_payment_beyond_5_days_is_not_assumed_paid():
    late = txn(date(2026, 11, 28), "28000.00", "Landlord")
    assert statuses(bills([rent()], [late]))[0] == (date(2026, 11, 10), "overdue")


def test_quarterly_current_cycle_and_history_start():
    insurance = tracked(name="Insurance", merchant="LIC", amount=D("12500.00"),
                        kind=RecurringKind.INSURANCE, frequency=Frequency.QUARTERLY,
                        day_of_month=15, start_date=date(2026, 1, 15))  # fmt: skip
    assert statuses(bills([insurance], [])) == [(date(2026, 10, 15), "overdue")]
    assert rec.bills_history_start([insurance], AS_OF) == date(2026, 10, 10)
    assert rec.bills_history_start([], AS_OF) == AS_OF


def test_paid_by_linked_transaction_even_with_other_amount():
    p = tracked()
    t = txn(date(2026, 11, 24), "999.00", "Something else", recurring_payment_id=p.id)
    [first, _] = bills([p], [t])
    assert first.status == "paid" and first.paid_transaction_id == t.id


def test_paid_by_strict_unlinked_match():
    t = txn(date(2026, 11, 27), "700.00", "NETFLIX")  # +7.9%, 2 days late
    assert bills([tracked()], [t])[0].status == "paid"


@pytest.mark.parametrize(
    "record",
    [
        txn(date(2026, 11, 25), "1200.00", "Netflix"),  # merchant only: amount differs 85%
        txn(date(2026, 11, 19), "649.00", "Netflix"),  # 6 days before due
        txn(date(2026, 11, 25), "649.00", "Netflix", txn_type=TxnType.INCOME),
        txn(date(2026, 11, 25), "649.00", "Netflix", account_id=uuid.uuid4()),
        txn(date(2026, 11, 25), "649.00", "Netflix", recurring_payment_id=uuid.uuid4()),
        txn(date(2026, 11, 25), "649.00", "NETFLIX.COM"),  # normalises differently
    ],
)
def test_not_paid_without_strong_evidence(record):
    p = tracked(account_id=uuid.uuid4())
    assert bills([p], [record])[0].status == "overdue"


def test_payment_without_merchant_is_paid_only_by_linked_transactions():
    p = tracked(merchant=None, match_key=None)
    assert bills([p], [txn(date(2026, 11, 25), "649.00", "Netflix")])[0].status == "overdue"


def test_one_transaction_pays_only_one_due_date():
    a = tracked(name="Netflix A", day_of_month=28, start_date=date(2026, 1, 28))
    b = tracked(name="Netflix B", day_of_month=30, start_date=date(2026, 1, 30), match_key=None)
    result = bills([a, b], [txn(date(2026, 11, 29), "649.00", "Netflix")], days=7)
    assert [(x.name, x.status) for x in result] == [("Netflix A", "paid"), ("Netflix B", "overdue")]


def test_inactive_ended_and_future_payments_excluded_and_bills_estimated():
    assert bills([tracked(is_active=False), tracked(end_date=date(2026, 11, 1)),
                  tracked(start_date=date(2027, 3, 1), day_of_month=1)], []) == []  # fmt: skip
    utility = tracked(kind=RecurringKind.BILL, merchant="BESCOM", match_key=None)
    assert all(b.amount_is_estimate for b in bills([utility], []))


def test_weekly_due_dates_and_tight_paid_window():
    p = tracked(
        frequency=Frequency.WEEKLY, day_of_month=None, start_date=date(2026, 11, 2),
        merchant="Ramesh Driver", amount=D("1500.00"), kind=RecurringKind.OTHER,
    )  # fmt: skip
    t = txn(date(2026, 11, 30), "1500.00", "Ramesh Driver")
    assert statuses(bills([p], [t], days=7)) == [
        (date(2026, 11, 30), "paid"),
        (date(2026, 12, 7), "due_soon"),
    ]


# ---------- amount changes on tracked payments (I1) -----------------------------------------


def change_for(payment, records, others=()):
    return rec.latest_amount_change(payment, records, [payment, *others], AS_OF)


def swiggy_one():
    return tracked(name="Swiggy One", merchant="Swiggy", amount=D("299.00"), day_of_month=10,
                   start_date=date(2026, 1, 10))  # fmt: skip


def test_price_rise_on_tracked_payment():
    p = tracked(day_of_month=20, start_date=date(2026, 1, 20))
    change, last = change_for(p, [txn(date(2026, 11, 20), "799.00", "Netflix")])
    assert (change.previous, change.latest, change.change) == (
        D("649.00"),
        D("799.00"),
        D("150.00"),
    )
    assert change.ratio == D("0.2311") and last.amount == D("799.00")


def test_food_order_outside_the_due_window_is_not_a_price_rise():
    records = [
        txn(date(2026, 11, 10), "299.00", "Swiggy"),
        txn(date(2026, 11, 29), "486.50", "Swiggy"),
    ]
    assert change_for(swiggy_one(), records) is None


def test_ambiguous_window_is_skipped():
    records = [
        txn(date(2026, 11, 10), "299.00", "Swiggy"),
        txn(date(2026, 11, 12), "486.50", "Swiggy"),
    ]
    assert change_for(swiggy_one(), records) is None


def test_sole_payment_in_window_with_new_price_is_reported():
    records = [
        txn(date(2026, 10, 10), "299.00", "Swiggy"),
        txn(date(2026, 11, 11), "349.00", "Swiggy"),
        txn(date(2026, 11, 25), "620.00", "Swiggy"),
    ]
    change, last = change_for(swiggy_one(), records)
    assert change.change == D("50.00") and last.txn_date == date(2026, 11, 11)


def test_no_alert_for_small_change_or_no_payments():
    p = tracked(day_of_month=20, start_date=date(2026, 1, 20))
    assert change_for(p, [txn(date(2026, 11, 20), "654.00", "Netflix")]) is None
    assert change_for(p, []) is None


def test_second_subscription_is_not_mistaken_for_a_price_rise():
    a = tracked(day_of_month=5, start_date=date(2026, 1, 5))
    b = tracked(amount=D("199.00"), day_of_month=5, start_date=date(2026, 1, 5), match_key="k2")
    records = [txn(date(2026, 11, 5), "199.00", "Netflix")]
    assert change_for(a, records, [b]) is None
    assert change_for(b, records, [a]) is None


def test_linked_payment_always_counts():
    p = tracked()
    t = txn(date(2026, 11, 2), "849.00", "Netflix Intl", recurring_payment_id=p.id)
    change, _ = change_for(p, [t], [tracked(amount=D("199.00"))])
    assert change.change == D("200.00")


def test_same_key_on_another_day_does_not_hide_a_candidate():
    base = monthly("Netflix", ["649.00"] * 6, JUNE, 20)
    other = tracked(amount=D("199.00"), day_of_month=5, start_date=date(2026, 1, 5))
    assert [c.match_key for c in detect(base, [other])] == ["expense:netflix"]


def test_busy_merchant_food_orders_do_not_form_a_fake_monthly_series():
    # an order around the 4th every month plus many other orders: varying amounts
    monthly_ish = monthly("Swiggy", ["705.81", "540.20", "880.00", "690.35", "612.90", "780.55"],
                          JUNE, 4, category_id=FOOD_CAT)  # fmt: skip
    others = [txn(date(2026, 6 + i // 3, 10 + 6 * (i % 3)), f"{300 + 37 * i}.00", "Swiggy",
                  category_id=FOOD_CAT) for i in range(18)]  # fmt: skip
    assert detect(monthly_ish + others) == []


def test_repeat_share():
    assert rec._repeat_share([D("649"), D("649"), D("649"), D("799"), D("799")]) == D("0.75")
    assert rec._repeat_share([D("1")]) == 0
