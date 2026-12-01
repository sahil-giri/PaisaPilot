"""Analytics HTTP layer and period handling, without a database."""

import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.dialects import postgresql

from app.api.deps import get_current_user
from app.api.v1.analytics import build_categories, build_summary, build_trends
from app.core.errors import AppError
from app.core.time import add_months, month_start, today_ist
from app.db.session import get_db
from app.engines.analytics import CategoryInfo, TxnRecord
from app.main import app
from app.models.enums import TxnType
from app.services import analytics as svc

USER = uuid.UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")


class _FakeUser:
    id = USER


@pytest.fixture
def authed_client(client):
    app.dependency_overrides[get_current_user] = lambda: _FakeUser()
    app.dependency_overrides[get_db] = lambda: None
    yield client
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(get_db, None)


@pytest.mark.parametrize("path", ["summary", "categories", "trends"])
def test_analytics_requires_auth(client, path):
    app.dependency_overrides[get_db] = lambda: None
    try:
        assert client.get(f"/api/v1/analytics/{path}").status_code == 401
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.parametrize(
    ("path", "code"),
    [
        ("summary?dateFrom=2026-11-30&dateTo=2026-11-01", "INVALID_DATE_RANGE"),
        ("summary?dateFrom=2020-01-01&dateTo=2026-11-01", "DATE_RANGE_TOO_LARGE"),
        ("summary?merchantLimit=0", "VALIDATION_ERROR"),
        ("categories?txnType=bogus", "VALIDATION_ERROR"),
        ("trends?months=0", "VALIDATION_ERROR"),
        ("trends?months=25", "VALIDATION_ERROR"),
        ("trends?endMonth=2026-13", "VALIDATION_ERROR"),
        ("trends?endMonth=11-2026", "VALIDATION_ERROR"),
        (f"trends?endMonth={add_months(today_ist(), 1):%Y-%m}", "INVALID_MONTH"),
    ],
)
def test_analytics_rejects_bad_params(authed_client, path, code):
    r = authed_client.get(f"/api/v1/analytics/{path}")
    assert r.status_code == 422, r.text
    assert r.json()["error"]["code"] == code


def test_resolve_period_defaults_to_current_month():
    start, end = svc.resolve_period(None, None)
    assert end == today_ist()
    assert start == month_start(today_ist())


def test_resolve_period_with_only_date_to():
    assert svc.resolve_period(None, date(2026, 8, 20)) == (date(2026, 8, 1), date(2026, 8, 20))


def test_trend_range_spans_whole_months():
    assert svc.trend_range(date(2026, 11, 1), 6) == (date(2026, 6, 1), date(2026, 11, 30))


def test_records_query_is_scoped_and_bounded():
    sql = str(
        svc.records_query(USER, date(2026, 11, 1), date(2026, 11, 30)).compile(
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
    )
    assert "transactions.user_id =" in sql
    assert "transactions.txn_date >= '2026-11-01'" in sql
    assert "transactions.txn_date <= '2026-11-30'" in sql


def test_response_builders_emit_decimal_strings():
    recs = [
        TxnRecord(date(2026, 11, 1), TxnType.INCOME, Decimal("50000.00")),
        TxnRecord(date(2026, 11, 3), TxnType.EXPENSE, Decimal("1234.50"), None, "Zomato"),
    ]
    s = build_summary(recs, date(2026, 11, 1), date(2026, 11, 30), 5).model_dump(mode="json")
    assert s["totalIncome"] == "50000.00"
    assert s["totalExpenses"] == "1234.50"
    assert s["savingsRate"] == 0.9753  # (50,000 - 1,234.50) / 50,000
    assert s["topMerchants"] == [
        {"merchant": "Zomato", "totalSpent": "1234.50", "transactionCount": 1}
    ]
    c = build_categories(
        recs, {}, date(2026, 11, 1), date(2026, 11, 30), TxnType.EXPENSE
    ).model_dump(mode="json")
    assert c["total"] == "1234.50"
    assert c["items"][0]["share"] == 1.0
    t = build_trends(recs, date(2026, 11, 1), 2).model_dump(mode="json")
    assert [m["month"] for m in t["months"]] == ["2026-10", "2026-11"]
    assert t["months"][0]["savingsRate"] is None


def test_category_lookup_shape():
    info = CategoryInfo("groceries", "Groceries", "Food")
    assert info.slug == "groceries"


def test_parse_month_rejects_garbage():
    with pytest.raises(AppError):
        svc.parse_month("2026-00")
