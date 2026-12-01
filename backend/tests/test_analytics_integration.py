"""Analytics endpoints against real PostgreSQL (TEST_DATABASE_URL)."""

from datetime import date

import pytest

from app.models.enums import TxnType
from tests.factories import make_txn, make_user

pytestmark = pytest.mark.integration

NOV = "dateFrom=2026-11-01&dateTo=2026-11-30"


@pytest.fixture
def seeded(db_session):
    asha, a_auth = make_user(db_session, "asha@example.in", "Asha")
    rohan, r_auth = make_user(db_session, "rohan@example.in", "Rohan")
    make_txn(
        db_session,
        asha,
        amount="120000.00",
        txn_type=TxnType.INCOME,
        category_slug="salary",
        txn_date=date(2026, 11, 1),
    )
    make_txn(
        db_session,
        asha,
        amount="28000.00",
        category_slug="rent",
        merchant="Mr. Kumar",
        txn_date=date(2026, 11, 5),
    )
    make_txn(db_session, asha, amount="4250.75", merchant="BigBasket", txn_date=date(2026, 11, 8))
    make_txn(
        db_session,
        asha,
        amount="15000.00",
        txn_type=TxnType.INVESTMENT,
        category_slug="sip_mutual_funds",
        txn_date=date(2026, 11, 10),
    )
    make_txn(
        db_session,
        asha,
        amount="12000.00",
        txn_type=TxnType.TRANSFER,
        category_slug="credit_card_payment",
        txn_date=date(2026, 11, 12),
    )
    # Rohan's data must never appear in Asha's analytics
    make_txn(
        db_session,
        rohan,
        amount="999999.00",
        txn_type=TxnType.INCOME,
        category_slug="salary",
        txn_date=date(2026, 11, 1),
    )
    make_txn(db_session, rohan, amount="55555.00", merchant="BigBasket", txn_date=date(2026, 11, 2))
    return a_auth, r_auth


def test_summary(db_client, seeded):
    a_auth, _ = seeded
    s = db_client.get(f"/api/v1/analytics/summary?{NOV}", headers=a_auth).json()
    assert s["totalIncome"] == "120000.00"
    assert s["totalExpenses"] == "32250.75"
    assert s["totalInvestments"] == "15000.00"
    assert s["totalTransfers"] == "12000.00"
    assert s["netSavings"] == "87749.25"
    assert s["savingsRate"] == 0.7312  # 87,749.25 / 1,20,000 = 0.731243...
    assert s["netCashFlow"] == "72749.25"
    assert s["transactionCount"] == 5
    assert [m["merchant"] for m in s["topMerchants"]] == ["Mr. Kumar", "BigBasket"]
    assert s["topMerchants"][1]["totalSpent"] == "4250.75"  # not Rohan's 55,555


def test_categories(db_client, seeded):
    a_auth, _ = seeded
    c = db_client.get(f"/api/v1/analytics/categories?{NOV}", headers=a_auth).json()
    assert c["total"] == "32250.75"
    assert [(i["slug"], i["total"]) for i in c["items"]] == [
        ("rent", "28000.00"),
        ("groceries", "4250.75"),
    ]
    assert [i["share"] for i in c["items"]] == [0.8682, 0.1318]  # 28,000 / 32,250.75
    assert sum(i["share"] for i in c["items"]) == pytest.approx(1.0)


def test_trends(db_client, seeded):
    a_auth, _ = seeded
    t = db_client.get("/api/v1/analytics/trends?months=2&endMonth=2026-11", headers=a_auth).json()
    oct_, nov = t["months"]
    assert oct_["month"] == "2026-10" and oct_["income"] == "0.00"
    assert nov["income"] == "120000.00" and nov["expenses"] == "32250.75"


def test_other_user_sees_only_their_own(db_client, seeded):
    _, r_auth = seeded
    s = db_client.get(f"/api/v1/analytics/summary?{NOV}", headers=r_auth).json()
    assert s["totalIncome"] == "999999.00"
    assert s["totalExpenses"] == "55555.00"
    assert s["transactionCount"] == 2
