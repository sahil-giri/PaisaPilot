"""/api/v1/budgets: HTTP, validation, ownership and responses. No database (in-memory fakes)."""

import uuid
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import IntegrityError

from app.api.deps import get_current_user
from app.db.session import get_db
from app.main import app
from app.models.budget import Budget
from app.models.enums import TxnType
from app.services import budgets as svc
from tests.ledger import txn

URL = "/api/v1/budgets"
USER = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
AS_OF = date(2026, 12, 10)
FOOD, GROC, SALARY = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
CATEGORIES = {
    FOOD: SimpleNamespace(
        id=FOOD, name="Food Delivery", group="Food", kind=TxnType.EXPENSE, is_essential=False
    ),
    GROC: SimpleNamespace(
        id=GROC, name="Groceries", group="Food", kind=TxnType.EXPENSE, is_essential=True
    ),
    SALARY: SimpleNamespace(
        id=SALARY, name="Salary", group="Income", kind=TxnType.INCOME, is_essential=False
    ),
}
OUT_KEYS = [
    "id",
    "categoryId",
    "category",
    "categoryGroup",
    "isEssential",
    "month",
    "limitAmount",
    "spent",
    "remaining",
    "overBy",
    "utilization",
    "projectedSpend",
    "status",
    "transactionCount",
]


class FakeSession:
    def __init__(self, commit_error=None):
        self.calls, self.commit_error = [], commit_error

    def add(self, obj):
        self.calls.append(("add", obj))
        if obj.id is None:
            obj.id = uuid.uuid4()

    def commit(self):
        self.calls.append(("commit", None))
        if self.commit_error:
            raise self.commit_error

    def rollback(self):
        self.calls.append(("rollback", None))

    def refresh(self, obj):
        self.calls.append(("refresh", obj))

    def delete(self, obj):
        self.calls.append(("delete", obj))

    @property
    def kinds(self):
        return [k for k, _ in self.calls]


def budget(category=FOOD, limit="5000.00", month=date(2026, 12, 1), user=USER):
    return Budget(
        id=uuid.uuid4(),
        user_id=user,
        category_id=category,
        month=month,
        limit_amount=D(limit),
        is_demo=False,
    )


class _User:
    id = USER


@pytest.fixture
def env(client, monkeypatch):
    state = {"rows": [], "records": [], "session": FakeSession(), "fetches": []}

    def fetch_records(db, user_id, start, end):
        state["fetches"].append((user_id, start, end))
        return [r for r in state["records"] if start <= r.txn_date <= end]

    def rows(db, user_id, month):
        return [b for b in state["rows"] if b.user_id == user_id and b.month == month]

    def get_owned(db, model, obj_id, user_id):
        return next((b for b in state["rows"] if b.id == obj_id and b.user_id == user_id), None)

    monkeypatch.setattr(svc, "_rows", rows)
    monkeypatch.setattr(svc, "_categories", lambda db, user_id: CATEGORIES)
    monkeypatch.setattr(svc, "fetch_records", fetch_records)
    monkeypatch.setattr(svc, "get_financial_owned", get_owned)
    monkeypatch.setattr(svc, "today_ist", lambda: AS_OF)
    app.dependency_overrides[get_current_user] = lambda: _User()
    app.dependency_overrides[get_db] = lambda: state["session"]
    yield client, state
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(get_db, None)


def food(d, amount):
    return txn(d, amount, "Swiggy", category_id=FOOD)


# ---------- list ----------


def test_list_current_month_with_summary_and_alerts(env):
    client, state = env
    state["rows"] += [budget(FOOD, "5000.00"), budget(GROC, "12000.00")]
    state["records"] = [
        food(date(2026, 12, 3), "5420.00"),
        txn(date(2026, 12, 4), "4100.00", "BigBasket", category_id=GROC),
    ]
    r = client.get(URL)
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["month"], body["asOf"], body["monthPhase"]) == ("2026-12", "2026-12-10", "current")
    assert body["algorithmVersion"] == "budgets-1.0"
    food_item, groc_item = body["items"]  # ordered by category name
    assert list(food_item) == OUT_KEYS
    assert (food_item["category"], food_item["status"], food_item["overBy"]) == (
        "Food Delivery",
        "exceeded",
        "420.00",
    )
    assert food_item["utilization"] == 1.084 and food_item["projectedSpend"] == "16802.00"
    # Groceries: 4100 of 12000 (34%) but projected 4100 x 31/10 = 12710 > 12000 -> warning
    assert (groc_item["status"], groc_item["projectedSpend"]) == ("warning", "12710.00")
    assert body["summary"] == {
        "budgetCount": 2,
        "totalLimit": "17000.00",
        "totalSpent": "9520.00",
        "totalRemaining": "7480.00",
        "totalOverBy": "0.00",
        "utilization": 0.56,
        "status": "exceeded",
        "counts": {"healthy": 0, "warning": 1, "exceeded": 1},
    }
    assert [a["code"] for a in body["alerts"]] == ["BUDGET_EXCEEDED", "BUDGET_PROJECTED_OVERSPEND"]
    assert body["alerts"][0]["message"] == (
        "Food Delivery: ₹5,420.00 spent in Dec 2026, ₹420.00 over the ₹5,000.00 budget."
    )
    assert body["alerts"][0]["severity"] == "critical"
    assert state["fetches"] == [(USER, date(2026, 12, 1), AS_OF)]


def test_near_limit_alert_message(env):
    client, state = env
    state["rows"].append(budget(GROC, "12000.00", month=date(2026, 11, 1)))
    state["records"] = [txn(date(2026, 11, 4), "10100.00", "BigBasket", category_id=GROC)]
    body = client.get(f"{URL}?month=2026-11").json()
    assert body["monthPhase"] == "past" and body["items"][0]["projectedSpend"] == "10100.00"
    [alert] = body["alerts"]
    assert alert["code"] == "BUDGET_NEAR_LIMIT"
    assert (
        alert["message"]
        == "Groceries: 84% of the ₹12,000.00 budget used in Nov 2026 (₹1,900.00 left)."
    )


def test_empty_month(env):
    client, state = env
    body = client.get(f"{URL}?month=2027-03").json()
    assert body["items"] == [] and body["alerts"] == [] and body["monthPhase"] == "future"
    assert body["summary"]["status"] is None and body["summary"]["utilization"] is None
    assert state["fetches"] == []  # nothing to compute: no transaction query


@pytest.mark.parametrize("month", ["2026-13", "2026-1", "26-12", "1999-12", "2028-01", "x"])
def test_invalid_month(env, month):
    client, _ = env
    r = client.get(f"{URL}?month={month}")
    assert r.status_code == 422
    assert r.json()["error"]["code"] in {"INVALID_MONTH", "VALIDATION_ERROR"}


def test_month_up_to_12_months_ahead_is_allowed(env):
    client, _ = env
    assert client.get(f"{URL}?month=2027-12").status_code == 200


# ---------- create ----------


def test_create_returns_computed_budget(env):
    client, state = env
    state["records"] = [food(date(2026, 12, 3), "1250.00")]
    body = {"categoryId": str(FOOD), "month": "2026-12", "limitAmount": "5000.00"}
    r = client.post(URL, json=body)
    assert r.status_code == 201, r.text
    j = r.json()
    assert (j["spent"], j["remaining"], j["utilization"], j["status"]) == (
        "1250.00",
        "3750.00",
        0.25,
        "healthy",
    )
    saved = state["session"].calls[0][1]
    assert (saved.user_id, saved.month, saved.is_demo) == (USER, date(2026, 12, 1), False)


@pytest.mark.parametrize(
    "body,status,code",
    [
        ({"categoryId": "new"}, 404, "CATEGORY_NOT_FOUND"),
        ({"categoryId": str(SALARY)}, 422, "CATEGORY_NOT_EXPENSE"),
        ({"limitAmount": "0.00"}, 422, "VALIDATION_ERROR"),
        ({"limitAmount": "-5.00"}, 422, "VALIDATION_ERROR"),
        ({"limitAmount": 5000.5}, 422, "VALIDATION_ERROR"),
        ({"limitAmount": "1.005"}, 422, "VALIDATION_ERROR"),
        ({"month": "2026-1"}, 422, "VALIDATION_ERROR"),
        ({"month": "2028-01"}, 422, "INVALID_MONTH"),
        ({"isDemo": True}, 422, "VALIDATION_ERROR"),
        ({"category_id": str(FOOD)}, 422, "VALIDATION_ERROR"),
    ],
)
def test_create_validation(env, body, status, code):
    client, state = env
    payload = {"categoryId": str(FOOD), "month": "2026-12", "limitAmount": "5000.00", **body}
    if payload.get("categoryId") == "new":
        payload["categoryId"] = str(uuid.uuid4())
    r = client.post(URL, json=payload)
    assert (r.status_code, r.json()["error"]["code"]) == (status, code)
    assert "commit" not in state["session"].kinds


def test_duplicate_budget_is_409(env):
    client, state = env
    existing = budget(FOOD)
    state["rows"].append(existing)
    r = client.post(URL, json={"categoryId": str(FOOD), "month": "2026-12", "limitAmount": "6000"})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "BUDGET_ALREADY_EXISTS"
    assert r.json()["error"]["details"] == {"budgetId": str(existing.id)}


def test_same_category_other_month_is_allowed(env):
    client, state = env
    state["rows"].append(budget(FOOD, month=date(2026, 11, 1)))
    r = client.post(URL, json={"categoryId": str(FOOD), "month": "2026-12", "limitAmount": "6000"})
    assert r.status_code == 201


@pytest.mark.parametrize(
    "error_text,code",
    [
        ("uq_budgets_user_category_month", "BUDGET_ALREADY_EXISTS"),
        ("fk_budgets_category", "DATA_CONFLICT"),
    ],
)
def test_concurrent_create_conflicts(env, error_text, code):
    client, state = env
    state["session"] = FakeSession(IntegrityError("INSERT", {}, Exception(error_text)))
    app.dependency_overrides[get_db] = lambda: state["session"]
    r = client.post(URL, json={"categoryId": str(FOOD), "month": "2026-12", "limitAmount": "6000"})
    assert (r.status_code, r.json()["error"]["code"]) == (409, code)
    assert state["session"].kinds == ["add", "commit", "rollback"]


# ---------- update, delete, ownership ----------


def test_patch_changes_the_limit_only(env):
    client, state = env
    b = budget(FOOD, "5000.00")
    state["rows"].append(b)
    state["records"] = [food(date(2026, 12, 3), "4500.00")]
    r = client.patch(f"{URL}/{b.id}", json={"limitAmount": "6000.00"})
    assert r.status_code == 200
    assert (r.json()["limitAmount"], r.json()["status"]) == ("6000.00", "warning")
    assert b.limit_amount == D("6000.00")


@pytest.mark.parametrize(
    "body", [{}, {"limitAmount": None}, {"categoryId": str(GROC)}, {"month": "2026-11"}]
)
def test_patch_validation(env, body):
    client, state = env
    b = budget()
    state["rows"].append(b)
    assert client.patch(f"{URL}/{b.id}", json=body).status_code == 422


def test_other_users_budget_is_404_and_untouched(env):
    client, state = env
    theirs = budget(user=uuid.uuid4())
    state["rows"].append(theirs)
    for r in (
        client.patch(f"{URL}/{theirs.id}", json={"limitAmount": "1.00"}),
        client.delete(f"{URL}/{theirs.id}"),
    ):
        assert (r.status_code, r.json()["error"]["code"]) == (404, "BUDGET_NOT_FOUND")
    assert theirs.limit_amount == D("5000.00") and state["session"].calls == []
    assert client.get(URL).json()["items"] == []  # not listed either


def test_delete(env):
    client, state = env
    b = budget()
    state["rows"].append(b)
    r = client.delete(f"{URL}/{b.id}")
    assert r.status_code == 204 and r.content == b""
    assert state["session"].kinds == ["delete", "commit"]


# ---------- recommendations ----------


def test_recommendations(env):
    client, state = env
    state["rows"].append(budget(GROC, "12000.00"))
    state["records"] = [
        food(date(2026, m, 10), a) for m, a in ((9, "4800.00"), (10, "5252.42"), (11, "4100.00"))
    ]
    r = client.get(f"{URL}/recommendations?month=2026-12")
    assert r.status_code == 200
    body = r.json()
    assert body["basedOnMonths"] == ["2026-09", "2026-10", "2026-11"]
    food_rec, groc_rec = body["items"]
    assert food_rec == {
        "categoryId": str(FOOD),
        "category": "Food Delivery",
        "isEssential": False,
        "monthsOfHistory": 3,
        "medianMonthlySpend": "4800.00",
        "recommendedLimit": "4400.00",
        "basis": "discretionary_minus_10_percent",
        "currentLimit": None,
    }
    assert (groc_rec["currentLimit"], groc_rec["recommendedLimit"]) == ("12000.00", None)
    assert state["fetches"][0] == (USER, date(2026, 9, 1), date(2026, 11, 30))


# ---------- auth and OpenAPI ----------


@pytest.mark.parametrize(
    "method,path",
    [
        ("get", ""),
        ("post", ""),
        ("get", "/recommendations"),
        ("patch", f"/{uuid.uuid4()}"),
        ("delete", f"/{uuid.uuid4()}"),
    ],
)
def test_requires_authentication(client, method, path):
    app.dependency_overrides[get_db] = lambda: None
    try:
        kwargs = {"json": {}} if method in ("post", "patch") else {}
        r = getattr(client, method)(f"{URL}{path}", **kwargs)
    finally:
        app.dependency_overrides.pop(get_db, None)
    assert (r.status_code, r.json()["error"]["code"]) == (401, "NOT_AUTHENTICATED")


def test_unknown_query_parameter(env):
    client, _ = env
    r = client.get(f"{URL}?month=2026-12&categoryId=x")
    assert r.status_code == 422 and r.json()["error"]["code"] == "UNKNOWN_QUERY_PARAMETER"


def test_openapi_documents_budgets(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert set(paths[URL]) == {"get", "post"}
    assert set(paths[f"{URL}/{{budget_id}}"]) == {"patch", "delete"}
    assert "get" in paths[f"{URL}/recommendations"]
    assert all(op.get("security") for op in paths[URL].values())
