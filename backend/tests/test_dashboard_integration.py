"""GET /api/v1/dashboard/overview against real PostgreSQL (TEST_DATABASE_URL only).

"Today" is pinned to 20 Nov 2026 (the contract example date) by patching the service's
today_ist; the endpoint itself still takes no query parameters.
"""

from datetime import date

import pytest
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.time import today_ist
from app.models.enums import TxnType
from app.models.recurring import RecurringPayment
from app.services import dashboard as dashboard_service
from app.services import demo as demo_svc
from tests.factories import make_txn, make_user
from tests.test_dashboard_engine import (
    AS_OF,
    EXPECTED_EXAMPLE,
    FIXTURE_A_ROWS,
    FIXTURE_B_EXTRA_ROWS,
)

pytestmark = pytest.mark.integration

URL = "/api/v1/dashboard/overview"
NOV = "dateFrom=2026-11-01&dateTo=2026-11-20"


@pytest.fixture
def pinned_today(monkeypatch):
    monkeypatch.setattr(dashboard_service, "today_ist", lambda: AS_OF)


def insert_rows(db, user, rows):
    for txn_date, txn_type, amount, slug in rows:
        make_txn(db, user, amount=amount, txn_type=txn_type, txn_date=txn_date, category_slug=slug)


# ---------- end to end ------------------------------------------------------------------


PHASE2_KEYS = {
    "availability",
    "healthScore",
    "upcomingBills",
    "upcomingBillsTotal",
    "leaks",
    "leaksMonthlyTotal",
}


def v03_figures(body: dict) -> dict:
    """The v0.3 part of a response; the Phase 2 parts (v0.4) depend on the user's other data."""
    return {k: v for k, v in body.items() if k not in PHASE2_KEYS}


def test_fixture_a_end_to_end_equals_contract_example(db_client, db_session, pinned_today):
    user, auth = make_user(db_session, "asha@example.in", "Asha")
    insert_rows(db_session, user, FIXTURE_A_ROWS)
    r = db_client.get(URL, headers=auth)
    assert r.status_code == 200, r.text
    assert v03_figures(r.json()) == v03_figures(EXPECTED_EXAMPLE)
    availability = r.json()["availability"]
    assert availability["upcomingBills"] is False  # no tracked recurring payments
    assert availability["leaks"] is True  # Jun-Oct: enough history


def test_fixture_b_end_to_end_investments_and_transfers(db_client, db_session, pinned_today):
    user, auth = make_user(db_session, "asha@example.in", "Asha")
    insert_rows(db_session, user, FIXTURE_A_ROWS + FIXTURE_B_EXTRA_ROWS)
    body = db_client.get(URL, headers=auth).json()
    assert body["thisMonth"]["investments"] == "20000.00"  # SIP 15,000 + stocks 5,000
    assert body["thisMonth"]["expenses"] == "65517.40"  # transfer and investments excluded
    assert body["netSurplusThisMonth"] == "54482.60"  # investments not subtracted
    assert body["thisMonth"]["savingsRate"] == 0.454
    assert body["cashflow"] == EXPECTED_EXAMPLE["cashflow"]
    assert body["spendingByCategory"] == EXPECTED_EXAMPLE["spendingByCategory"]


# ---------- user isolation --------------------------------------------------------------


def test_other_users_data_never_leaks(db_client, db_session, pinned_today):
    asha, asha_auth = make_user(db_session, "asha@example.in", "Asha")
    rohan, rohan_auth = make_user(db_session, "rohan@example.in", "Rohan")
    insert_rows(db_session, asha, FIXTURE_A_ROWS)
    # Rohan: large figures in every bucket, in both this month and the comparison window
    insert_rows(
        db_session,
        rohan,
        [
            (date(2026, 11, 1), TxnType.INCOME, "999999.00", "salary"),
            (date(2026, 11, 2), TxnType.EXPENSE, "55555.00", "groceries"),
            (date(2026, 11, 3), TxnType.INVESTMENT, "77777.00", "stocks"),
            (date(2026, 11, 4), TxnType.TRANSFER, "33333.00", "self_transfer"),
            (date(2026, 10, 2), TxnType.EXPENSE, "11111.00", "shopping"),
        ],
    )
    assert v03_figures(db_client.get(URL, headers=asha_auth).json()) == v03_figures(
        EXPECTED_EXAMPLE
    )
    rohan_body = db_client.get(URL, headers=rohan_auth).json()
    assert rohan_body["thisMonth"] == {
        "month": "2026-11",
        "income": "999999.00",
        "expenses": "55555.00",
        "investments": "77777.00",
        "savingsRate": 0.9444,  # (999,999 - 55,555) / 999,999
    }
    assert [c["category"] for c in rohan_body["spendingByCategory"]] == ["Groceries"]


# ---------- consistency with existing analytics ----------------------------------------


def test_matches_existing_analytics_endpoints(db_client, db_session, pinned_today):
    user, auth = make_user(db_session, "asha@example.in", "Asha")
    insert_rows(db_session, user, FIXTURE_A_ROWS + FIXTURE_B_EXTRA_ROWS)
    dash = db_client.get(URL, headers=auth).json()

    summary = db_client.get(f"/api/v1/analytics/summary?{NOV}", headers=auth).json()
    assert dash["thisMonth"]["income"] == summary["totalIncome"]
    assert dash["thisMonth"]["expenses"] == summary["totalExpenses"]
    assert dash["thisMonth"]["investments"] == summary["totalInvestments"]
    assert dash["thisMonth"]["savingsRate"] == summary["savingsRate"]
    assert dash["netSurplusThisMonth"] == summary["netSavings"]

    cats = db_client.get(f"/api/v1/analytics/categories?{NOV}", headers=auth).json()
    assert [(c["categoryId"], c["amount"], c["share"]) for c in dash["spendingByCategory"]] == [
        (c["categoryId"], c["total"], c["share"]) for c in cats["items"]
    ]

    trends = db_client.get(
        "/api/v1/analytics/trends?months=6&endMonth=2026-11", headers=auth
    ).json()
    assert dash["cashflow"] == [
        {"month": m["month"], "income": m["income"], "expenses": m["expenses"]}
        for m in trends["months"]
    ]


# ---------- authentication --------------------------------------------------------------


def test_authentication_required_and_inactive_user_rejected(db_client, db_session, pinned_today):
    assert db_client.get(URL).status_code == 401
    bad = db_client.get(URL, headers={"Authorization": "Bearer not.a.jwt"})
    assert bad.status_code == 401
    assert bad.json()["error"]["code"] == "NOT_AUTHENTICATED"

    user, auth = make_user(db_session, "asha@example.in", "Asha")
    assert db_client.get(URL, headers=auth).status_code == 200
    user.is_active = False
    db_session.flush()
    assert db_client.get(URL, headers=auth).status_code == 401


# ---------- demo user: recurring payments exist, bills stay unavailable (D14) ------------


def test_demo_user_gets_no_upcoming_bills(db_client, db_session, monkeypatch):
    monkeypatch.setattr(
        demo_svc,
        "get_settings",
        lambda: Settings(_env_file=None, environment="development", jwt_secret_key="x" * 40),
    )
    user, auth = make_user(db_session, "demo@paisapilot.local", "Demo")
    demo_svc.load_demo_data(db_session, user.id, today_ist())
    recurring = db_session.scalar(
        select(func.count())
        .select_from(RecurringPayment)
        .where(RecurringPayment.user_id == user.id)
    )
    assert recurring > 0  # demo data has recurring payments...

    body = db_client.get(URL, headers=auth).json()  # real "today" for demo data
    # v0.4: the demo's tracked recurring payments, history and health score are all used
    assert body["availability"]["upcomingBills"] is True and body["upcomingBills"]
    assert body["upcomingBillsTotal"] is not None
    assert body["availability"]["leaks"] is True and body["leaksMonthlyTotal"] is not None
    assert body["availability"]["healthScore"] is True and body["healthScore"]["score"] >= 0
    assert body["thisMonth"]["income"] != "0.00" or body["cashflow"][-2]["income"] != "0.00"


# ---------- date boundaries -------------------------------------------------------------


def test_date_boundaries(db_client, db_session, pinned_today):
    user, auth = make_user(db_session, "asha@example.in", "Asha")
    insert_rows(
        db_session,
        user,
        [
            (date(2026, 5, 31), TxnType.EXPENSE, "999.00", "groceries"),  # before the window
            (date(2026, 6, 1), TxnType.EXPENSE, "10.00", "groceries"),  # first day of window
            (date(2026, 11, 1), TxnType.EXPENSE, "20.00", "groceries"),  # first day of month
            (date(2026, 11, 20), TxnType.EXPENSE, "30.00", "groceries"),  # as_of: included
            (date(2026, 11, 21), TxnType.EXPENSE, "777.00", "groceries"),  # after as_of
        ],
    )
    body = db_client.get(URL, headers=auth).json()
    assert body["thisMonth"]["expenses"] == "50.00"
    assert body["cashflow"][0] == {"month": "2026-06", "income": "0.00", "expenses": "10.00"}
    assert body["cashflow"][-1] == {"month": "2026-11", "income": "0.00", "expenses": "50.00"}
    assert [c["amount"] for c in body["spendingByCategory"]] == ["50.00"]


# ---------- brand-new user --------------------------------------------------------------


def test_brand_new_user(db_client, db_session, pinned_today):
    _, auth = make_user(db_session, "new@example.in", "New User")
    body = db_client.get(URL, headers=auth).json()
    assert body["thisMonth"] == {
        "month": "2026-11",
        "income": "0.00",
        "expenses": "0.00",
        "investments": "0.00",
        "savingsRate": None,
    }
    assert body["netSurplusThisMonth"] == "0.00"
    assert len(body["cashflow"]) == 6
    assert all(p["income"] == p["expenses"] == "0.00" for p in body["cashflow"])
    assert body["spendingByCategory"] == []
    assert body["upcomingBills"] == [] and body["leaks"] == []
    assert body["healthScore"] is None
