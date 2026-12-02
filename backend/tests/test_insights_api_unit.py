"""/api/v1/insights: spending, leaks, alerts and summary over HTTP. No database (fakes)."""

import uuid
from datetime import date, timedelta
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from app.api.deps import get_current_user
from app.db.session import get_db
from app.engines.analytics import CategoryInfo
from app.main import app
from app.models.budget import Budget
from app.models.enums import Frequency, PaymentMode, RecurringKind, RecurringSource, TxnType
from app.models.recurring import RecurringPayment
from app.models.system_categories import SYSTEM_CATEGORIES, SYSTEM_CATEGORIES_BY_SLUG
from app.services import budgets as budgets_svc
from app.services import insights as svc
from app.services import recurring as recurring_svc
from tests.ledger import monthly, txn

URL = "/api/v1/insights"
USER = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
AS_OF = date(2026, 12, 2)
CAT = {s: c.id for s, c in SYSTEM_CATEGORIES_BY_SLUG.items()}
INFO = {c.id: CategoryInfo(c.slug, c.name, c.group) for c in SYSTEM_CATEGORIES}


def netflix_row(**over):
    values = {
        "id": uuid.uuid4(),
        "user_id": USER,
        "name": "Netflix",
        "merchant": "Netflix",
        "kind": RecurringKind.SUBSCRIPTION,
        "txn_type": TxnType.EXPENSE,
        "amount": D("649.00"),
        "frequency": Frequency.MONTHLY,
        "day_of_month": 20,
        "start_date": date(2026, 1, 20),
        "end_date": None,
        "next_due_date": None,
        "category_id": None,
        "account_id": None,
        "is_active": True,
        "is_demo": False,
        "source": RecurringSource.MANUAL,
        "match_key": "expense:netflix",
    }
    values.update(over)
    return RecurringPayment(**values)


class _User:
    id = USER


@pytest.fixture
def env(client, monkeypatch):
    state = {"ledger": [], "tracked": [], "budgets": [], "ledger_calls": []}

    def fetch_ledger(db, user_id, start, end):
        state["ledger_calls"].append((user_id, start, end))
        return [r for r in state["ledger"] if start <= r.txn_date <= end]

    def fetch_records(db, user_id, start, end):
        return [r for r in state["ledger"] if start <= r.txn_date <= end]

    monkeypatch.setattr(svc, "fetch_ledger", fetch_ledger)
    monkeypatch.setattr(svc, "category_lookup", lambda db, user_id: INFO)
    monkeypatch.setattr(recurring_svc, "_tracked_rows", lambda db, user_id: state["tracked"])
    monkeypatch.setattr(svc, "today_ist", lambda: AS_OF)
    monkeypatch.setattr(
        budgets_svc, "_rows", lambda db, user_id, m: [b for b in state["budgets"] if b.month == m]
    )
    monkeypatch.setattr(
        budgets_svc,
        "_categories",
        lambda db, user_id: {
            c.id: SimpleNamespace(
                id=c.id, name=c.name, group=c.group, kind=c.kind, is_essential=c.is_essential
            )
            for c in SYSTEM_CATEGORIES
        },
    )
    monkeypatch.setattr(budgets_svc, "fetch_records", fetch_records)
    app.dependency_overrides[get_current_user] = lambda: _User()
    app.dependency_overrides[get_db] = lambda: None
    yield client, state
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(get_db, None)


def spend(slug, d, amount, merchant="M", **kw):
    return txn(d, amount, merchant, category_id=CAT[slug], **kw)


def november_ledger():
    food_history = [
        spend("food_delivery", date(2026, 10, 1) - timedelta(days=10 * i), a, "Swiggy")
        for i, a in enumerate(["400.00", "450.00", "500.00", "550.00", "600.00", "650.00"])
    ]
    return [
        *food_history,
        spend("food_delivery", date(2026, 10, 5), "4000.00", "Swiggy"),
        spend("food_delivery", date(2026, 11, 15), "1800.00", "Swiggy"),  # unusual
        spend("groceries", date(2026, 11, 6), "600.00", "BigBasket"),
        spend("subscriptions", date(2026, 11, 20), "799.00", "Netflix"),  # price rise
        spend("bank_charges", date(2026, 11, 3), "590.00", "HDFC"),  # fee
        spend("shopping", date(2026, 11, 14), "1249.00", "Amazon", payment_mode=PaymentMode.UPI),
        spend("shopping", date(2026, 11, 14), "1249.00", "Amazon", payment_mode=PaymentMode.UPI),
    ]


# ---------- spending ----------


def test_spending_for_a_past_month(env):
    client, state = env
    state["ledger"] = november_ledger()
    state["tracked"] = [netflix_row()]
    r = client.get(f"{URL}/spending?month=2026-11")
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["month"], body["isPartialMonth"], body["algorithmVersion"]) == (
        "2026-11",
        False,
        "insights-1.0",
    )
    assert body["period"] == {"dateFrom": "2026-11-01", "dateTo": "2026-11-30"}
    assert body["comparedTo"] == {"dateFrom": "2026-10-01", "dateTo": "2026-10-31"}
    # Nov: 1800 + 600 + 799 + 590 + 2498 = 6287; Oct: 4000 + the 1 Oct history payment 400
    assert (body["totalSpent"], body["previousTotalSpent"]) == ("6287.00", "4400.00")
    assert body["change"] == "1887.00" and body["changeRatio"] == 0.4289
    food = next(c for c in body["categories"] if c["category"] == "Food Delivery")
    assert (food["amount"], food["previousAmount"], food["change"], food["changeRatio"]) == (
        "1800.00",
        "4400.00",
        "-2600.00",
        -0.5909,
    )
    [u] = body["unusualExpenses"]
    assert (u["amount"], u["typicalAmount"], u["rule"]) == ("1800.00", "550.00", "robust_z")
    assert u["historyCount"] == 7  # six small orders plus the Rs 4,000 one on 5 Oct
    assert u["explanation"].startswith("₹1,800.00 at Swiggy on 15 Nov 2026 is 3.3x")
    assert body["recurring"] == {
        "activeCount": 1,
        "monthlyOutflow": "649.00",
        "subscriptionCount": 1,
        "subscriptionsMonthly": "649.00",
    }
    assert state["ledger_calls"] == [(USER, date(2025, 11, 1), date(2026, 11, 30))]


def test_spending_current_month_is_partial_and_empty(env):
    client, _ = env
    body = client.get(f"{URL}/spending").json()
    assert (body["month"], body["isPartialMonth"]) == ("2026-12", True)
    assert body["period"] == {"dateFrom": "2026-12-01", "dateTo": "2026-12-02"}
    assert body["comparedTo"] == {"dateFrom": "2026-11-01", "dateTo": "2026-11-02"}
    assert (body["totalSpent"], body["changeRatio"], body["categories"]) == ("0.00", None, [])
    assert body["unusualExpenses"] == [] and body["recurring"]["activeCount"] == 0


# ---------- leaks ----------


def test_leaks_with_actual_and_possible_totals(env):
    client, state = env
    state["ledger"] = november_ledger()
    state["tracked"] = [netflix_row()]
    body = client.get(f"{URL}/leaks?month=2026-11").json()
    kinds = [(x["kind"], x["basis"], x["amount"], x["countsTowardTotal"]) for x in body["items"]]
    assert kinds == [
        ("subscription", "actual_cost_change", "150.00", True),
        ("fees", "actual_cost", "590.00", True),
        ("duplicate", "possible_duplicate_charge", "1249.00", False),
    ]
    assert body["items"][0]["title"] == "Netflix price went up"
    assert (body["actualMonthlyTotal"], body["possibleDuplicateTotal"]) == ("740.00", "1249.00")
    assert body["counts"] == {"subscription": 1, "fees": 1, "duplicate": 1}
    assert all(isinstance(t, str) for x in body["items"] for t in x["transactionIds"])


def test_price_rise_on_an_untracked_recurring_pattern(env):
    client, state = env
    state["ledger"] = monthly("Netflix", ["649.00"] * 5 + ["799.00"], date(2026, 6, 1), 20)
    [leak] = client.get(f"{URL}/leaks?month=2026-11").json()["items"]
    assert leak["id"].startswith("price_rise:expense:netflix:") and leak["amount"] == "150.00"


def test_no_leaks(env):
    client, _ = env
    body = client.get(f"{URL}/leaks?month=2026-11").json()
    assert body["items"] == [] and body["actualMonthlyTotal"] == "0.00"


# ---------- alerts and summary ----------


def _with_budget(state):
    state["budgets"].append(
        Budget(
            id=uuid.uuid4(),
            user_id=USER,
            category_id=CAT["shopping"],
            month=date(2026, 11, 1),
            limit_amount=D("2000.00"),
        )
    )


def test_alerts_most_serious_first(env):
    client, state = env
    state["ledger"] = november_ledger()
    state["tracked"] = [netflix_row()]
    _with_budget(state)  # Shopping: 2498 of 2000 -> exceeded
    body = client.get(f"{URL}/alerts?month=2026-11").json()
    assert [(a["severity"], a["code"]) for a in body["items"]] == [
        ("critical", "BUDGET_EXCEEDED"),
        ("warning", "POSSIBLE_DUPLICATE_CHARGE"),
        ("warning", "RECURRING_PRICE_RISE"),
        ("info", "BANK_FEES"),
        ("info", "UNUSUAL_EXPENSE"),
    ]
    assert body["counts"] == {"critical": 1, "warning": 2, "info": 2}
    dup = body["items"][1]
    assert dup["details"]["basis"] == "possible_duplicate_charge"
    assert dup["message"].startswith("Possible duplicate charge: 2 identical ₹1,249.00 payments")


def test_summary_for_the_dashboard(env):
    client, state = env
    state["ledger"] = november_ledger()
    state["tracked"] = [netflix_row()]
    _with_budget(state)
    body = client.get(f"{URL}/summary?month=2026-11").json()
    assert body["spending"] == {
        "totalSpent": "6287.00",
        "previousTotalSpent": "4400.00",
        "changeRatio": 0.4289,
        "topCategory": "Shopping",
    }
    assert body["budgets"]["status"] == "exceeded" and body["budgets"]["budgetCount"] == 1
    assert body["leaks"] == {
        "count": 3,
        "actualMonthlyTotal": "740.00",
        "possibleDuplicateTotal": "1249.00",
    }
    assert body["unusualExpenseCount"] == 1
    assert body["alertCounts"] == {"critical": 1, "warning": 2, "info": 2}


def test_summary_with_no_data(env):
    client, _ = env
    body = client.get(f"{URL}/summary").json()
    assert body["spending"]["topCategory"] is None and body["budgets"]["status"] is None
    assert body["alertCounts"] == {"critical": 0, "warning": 0, "info": 0}


# ---------- validation, auth, OpenAPI ----------

ENDPOINTS = ["spending", "leaks", "alerts", "summary"]


@pytest.mark.parametrize("endpoint", ENDPOINTS)
@pytest.mark.parametrize(
    "month,code",
    [
        ("2027-01", "INVALID_MONTH"),
        ("2026-1", "INVALID_MONTH"),
        ("1999-12", "INVALID_MONTH"),
        ("x", "INVALID_MONTH"),
    ],
)
def test_invalid_month(env, endpoint, month, code):
    client, _ = env
    r = client.get(f"{URL}/{endpoint}?month={month}")
    assert (r.status_code, r.json()["error"]["code"]) == (422, code)


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_unknown_query_parameter(env, endpoint):
    client, _ = env
    r = client.get(f"{URL}/{endpoint}?userId={uuid.uuid4()}")
    assert r.status_code == 422 and r.json()["error"]["code"] == "UNKNOWN_QUERY_PARAMETER"


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_requires_authentication(client, endpoint):
    app.dependency_overrides[get_db] = lambda: None
    try:
        r = client.get(f"{URL}/{endpoint}")
    finally:
        app.dependency_overrides.pop(get_db, None)
    assert (r.status_code, r.json()["error"]["code"]) == (401, "NOT_AUTHENTICATED")


def test_every_query_is_for_the_signed_in_user(env):
    client, state = env
    for endpoint in ENDPOINTS:
        client.get(f"{URL}/{endpoint}?month=2026-11")
    assert {call[0] for call in state["ledger_calls"]} == {USER}


def test_openapi_documents_insights(client):
    paths = client.get("/openapi.json").json()["paths"]
    for endpoint in ENDPOINTS:
        op = paths[f"{URL}/{endpoint}"]["get"]
        assert op.get("security") and {"401", "422"} <= set(op["responses"])
