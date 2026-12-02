"""M2 budgets and M3 insights on real PostgreSQL (Neon TEST branch only).

Uses the same non-migrating fixtures as tests/test_m1_integration.py: the TEST database must
already be at the code's head revision; every test runs in a rolled-back transaction. Not
run until database testing is approved.
"""

import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.models.budget import Budget
from app.services import budgets as budgets_svc
from app.services import demo as demo_svc
from app.services import insights as insights_svc
from tests.factories import cat_id, make_txn, make_user
from tests.test_m1_integration import AS_OF, api, m1_engine, session  # noqa: F401

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def pinned_today(monkeypatch):
    monkeypatch.setattr(budgets_svc, "today_ist", lambda: AS_OF)
    monkeypatch.setattr(insights_svc, "today_ist", lambda: AS_OF)


def test_budget_crud_usage_and_constraint(api, session):  # noqa: F811
    user, auth = make_user(session, "m2.crud@example.in")
    make_txn(
        session,
        user,
        amount="5420.00",
        txn_date=date(2026, 12, 1),
        category_slug="food_delivery",
        merchant="Swiggy",
    )
    body = {"categoryId": cat_id("food_delivery"), "month": "2026-12", "limitAmount": "5000.00"}
    r = api.post("/api/v1/budgets", json=body, headers=auth)
    assert r.status_code == 201, r.text
    assert (r.json()["spent"], r.json()["status"], r.json()["overBy"]) == (
        "5420.00",
        "exceeded",
        "420.00",
    )
    assert api.post("/api/v1/budgets", json=body, headers=auth).status_code == 409
    bad = {**body, "categoryId": cat_id("salary")}
    assert api.post("/api/v1/budgets", json=bad, headers=auth).json()["error"]["code"] == (
        "CATEGORY_NOT_EXPENSE"
    )
    budget_id = r.json()["id"]
    r = api.patch(f"/api/v1/budgets/{budget_id}", json={"limitAmount": "6000.00"}, headers=auth)
    assert r.status_code == 200 and r.json()["status"] == "warning"
    listed = api.get("/api/v1/budgets?month=2026-12", headers=auth).json()
    assert listed["summary"]["totalLimit"] == "6000.00"
    duplicate = pytest.raises(IntegrityError, match="uq_budgets_user_category_month")
    with duplicate, session.begin_nested():
        session.add(
            Budget(
                user_id=user.id,
                category_id=uuid.UUID(cat_id("food_delivery")),
                month=date(2026, 12, 1),
                limit_amount=Decimal("1.00"),
            )
        )
        session.flush()
    assert api.delete(f"/api/v1/budgets/{budget_id}", headers=auth).status_code == 204
    assert session.scalar(select(Budget).where(Budget.user_id == user.id)) is None


def test_budget_and_insight_isolation(api, session):  # noqa: F811
    asha, a_auth = make_user(session, "m2.asha@example.in")
    _, r_auth = make_user(session, "m2.rohan@example.in")
    make_txn(
        session,
        asha,
        amount="1249.00",
        txn_date=date(2026, 11, 14),
        category_slug="shopping",
        merchant="Amazon",
    )
    make_txn(
        session,
        asha,
        amount="1249.00",
        txn_date=date(2026, 11, 14),
        category_slug="shopping",
        merchant="Amazon",
    )
    body = {"categoryId": cat_id("shopping"), "month": "2026-11", "limitAmount": "2000.00"}
    budget_id = api.post("/api/v1/budgets", json=body, headers=a_auth).json()["id"]
    assert api.get("/api/v1/budgets?month=2026-11", headers=r_auth).json()["items"] == []
    for r in (
        api.patch(f"/api/v1/budgets/{budget_id}", json={"limitAmount": "1.00"}, headers=r_auth),
        api.delete(f"/api/v1/budgets/{budget_id}", headers=r_auth),
    ):
        assert r.status_code == 404
    assert api.get("/api/v1/insights/leaks?month=2026-11", headers=r_auth).json()["items"] == []
    mine = api.get("/api/v1/insights/leaks?month=2026-11", headers=a_auth).json()
    assert [x["kind"] for x in mine["items"]] == ["duplicate"]
    theirs = api.get("/api/v1/insights/summary?month=2026-11", headers=r_auth).json()
    assert theirs["spending"]["totalSpent"] == "0.00"


def test_insights_on_demo_data(api, session, monkeypatch):  # noqa: F811
    monkeypatch.setattr(
        demo_svc,
        "get_settings",
        lambda: Settings(_env_file=None, environment="development", jwt_secret_key="x" * 40),
    )
    user, auth = make_user(session, "m3.demo@example.in")
    demo_svc.load_demo_data(session, user.id, AS_OF)
    spending = api.get("/api/v1/insights/spending?month=2026-11", headers=auth).json()
    assert spending["totalSpent"] == "85732.47"  # the documented November expenses
    assert spending["unusualExpenses"] == []
    leaks = api.get("/api/v1/insights/leaks?month=2026-11", headers=auth).json()
    assert leaks["items"] == []
    budgets = api.get("/api/v1/budgets", headers=auth).json()
    assert budgets["summary"]["budgetCount"] == 3
    summary = api.get("/api/v1/insights/summary", headers=auth).json()
    assert summary["isPartialMonth"] is True
