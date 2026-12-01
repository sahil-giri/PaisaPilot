"""Wire-format conventions shared with the frontend (no database needed).

- JSON keys and query parameters are camelCase; Python stays snake_case.
- Money: decimal strings with exactly 2 places. Ratios: JSON numbers with <= 4 decimals.
- Dates: ISO 8601. Errors: {"error": {"code", "message", "details"}}.
"""

import json
import re
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.api.deps import get_current_user
from app.api.v1.analytics import build_categories, build_summary, build_trends
from app.db.session import get_db
from app.demo.generator import generate_demo_dataset
from app.engines.analytics import CategoryInfo, TxnRecord
from app.main import app
from app.models.enums import PaymentMode, TxnSource, TxnType
from app.models.system_categories import SYSTEM_CATEGORIES, SYSTEM_CATEGORIES_BY_SLUG
from app.schemas.transaction import TransactionCreate, TransactionOut

CAMEL = re.compile(r"^[a-z][a-zA-Z0-9]*$")
MONEY = re.compile(r"^-?\d{1,12}\.\d{2}$")


class _FakeUser:
    id = uuid.UUID("dddddddd-dddd-4ddd-8ddd-dddddddddddd")


@pytest.fixture
def authed_client(client):
    app.dependency_overrides[get_current_user] = lambda: _FakeUser()
    app.dependency_overrides[get_db] = lambda: None
    yield client
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(get_db, None)


def _walk_keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from _walk_keys(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk_keys(v)


# ---------- camelCase everywhere on the wire --------------------------------------------


def test_every_openapi_schema_property_is_camel_case(client):
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    bad = [
        f"{name}.{prop}"
        for name, schema in schemas.items()
        if name not in {"HTTPValidationError", "ValidationError"}  # FastAPI built-ins, unused
        for prop in schema.get("properties", {})
        if not CAMEL.match(prop)
    ]
    assert bad == []


def test_every_query_parameter_is_camel_case(client):
    paths = client.get("/openapi.json").json()["paths"]
    params = [
        p["name"]
        for ops in paths.values()
        for op in ops.values()
        for p in op.get("parameters", [])
        if p["in"] == "query"
    ]
    assert params, "expected some query parameters"
    assert [p for p in params if not CAMEL.match(p)] == []


def test_snake_case_request_keys_are_rejected(authed_client):
    r = authed_client.post(
        "/api/v1/transactions",
        json={
            "txn_type": "expense",
            "amount": "100.00",
            "txn_date": "2026-11-01",
            "description": "x",
            "payment_mode": "upi",
        },
    )
    assert r.status_code == 422
    fields = {d["field"] for d in r.json()["error"]["details"]}
    assert "body.txnType" in fields  # reported missing under its camelCase name
    assert "body.txn_type" in fields  # and the snake_case key as forbidden


def test_validation_errors_use_camel_case_field_paths(authed_client):
    r = authed_client.post("/api/v1/transactions", json={"txnType": "expense"})
    fields = {d["field"] for d in r.json()["error"]["details"]}
    assert {"body.amount", "body.txnDate", "body.paymentMode", "body.description"} <= fields


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/transactions?date_from=2026-11-01",
        "/api/v1/transactions?page_size=10",
        "/api/v1/analytics/summary?dateFrom=2026-11-01&date_to=2026-11-30",
        "/api/v1/analytics/trends?end_month=2026-11",
        "/api/v1/categories?type=expense",
    ],
)
def test_unknown_or_snake_case_query_params_are_rejected(client, path):
    """Without this, ?date_from= would be silently ignored and return the wrong period."""
    r = client.get(path)
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "UNKNOWN_QUERY_PARAMETER"
    assert err["details"]["unknown"]
    assert all(CAMEL.match(a) for a in err["details"]["allowed"])


def test_known_camel_case_query_params_pass_the_check(authed_client):
    r = authed_client.get("/api/v1/transactions?pageSize=101")
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"  # reached normal validation
    r = authed_client.get("/api/v1/analytics/summary?dateFrom=2026-11-30&dateTo=2026-11-01")
    assert r.json()["error"]["code"] == "INVALID_DATE_RANGE"


def test_error_envelope_keys_unchanged(client):
    body = client.get("/api/v1/transactions?bogus=1").json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "details"}


def test_response_model_built_from_orm_object_serialises_camel_case():
    cat = SYSTEM_CATEGORIES_BY_SLUG["groceries"]
    orm_like = SimpleNamespace(
        id=uuid.uuid4(),
        txn_type=TxnType.EXPENSE,
        amount=Decimal("2345.6"),
        txn_date=date(2026, 11, 15),
        description="Groceries - DMart",
        merchant="DMart",
        category=SimpleNamespace(
            id=cat.id, slug=cat.slug, name=cat.name, kind=cat.kind, group=cat.group
        ),
        account_id=None,
        payment_mode=PaymentMode.UPI,
        reference=None,
        notes=None,
        source=TxnSource.MANUAL,
        recurring_payment_id=None,
        created_at=datetime(2026, 11, 15, 4, 0, tzinfo=UTC),
        updated_at=datetime(2026, 11, 15, 4, 0, tzinfo=UTC),
    )
    data = json.loads(TransactionOut.model_validate(orm_like).model_dump_json())
    assert all(CAMEL.match(k) for k in _walk_keys(data))
    assert data["amount"] == "2345.60"
    assert data["txnDate"] == "2026-11-15"
    assert data["createdAt"] == "2026-11-15T04:00:00Z"
    assert data["category"]["slug"] == "groceries"


def test_request_model_exposes_snake_case_to_python():
    t = TransactionCreate.model_validate(
        {
            "txnType": "expense",
            "amount": "100",
            "txnDate": "2026-11-01",
            "description": "x",
            "paymentMode": "upi",
            "categoryId": str(SYSTEM_CATEGORIES_BY_SLUG["groceries"].id),
        }
    )
    dumped = t.model_dump()
    assert dumped["txn_type"] == TxnType.EXPENSE and "category_id" in dumped


# ---------- money and ratio precision ---------------------------------------------------

NOV = date(2026, 11, 1), date(2026, 11, 30)
LOOKUP = {c.id: CategoryInfo(c.slug, c.name, c.group) for c in SYSTEM_CATEGORIES}


def _demo_records():
    data = generate_demo_dataset(date(2026, 12, 2))
    return [
        TxnRecord(
            t.txn_date,
            t.txn_type,
            t.amount,
            SYSTEM_CATEGORIES_BY_SLUG[t.category_slug].id,
            t.merchant,
        )
        for t in data.transactions
    ]


def _json(model) -> dict:
    return json.loads(model.model_dump_json())


def test_money_fields_are_two_place_strings_everywhere():
    recs = _demo_records()
    nov = [r for r in recs if NOV[0] <= r.txn_date <= NOV[1]]
    docs = [
        _json(build_summary(nov, *NOV, 5)),
        _json(build_categories(nov, LOOKUP, *NOV, TxnType.EXPENSE)),
        _json(build_trends(recs, NOV[0], 6)),
    ]
    money_keys = {
        "totalIncome", "totalExpenses", "totalInvestments", "totalTransfers", "netSavings",
        "netCashFlow", "totalSpent", "total", "income", "expenses", "investments",
    }  # fmt: skip

    def check(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in money_keys:
                    assert isinstance(v, str) and MONEY.match(v), (k, v)
                check(v)
        elif isinstance(obj, list):
            for v in obj:
                check(v)

    for d in docs:
        check(d)


def test_ratios_are_json_numbers_with_at_most_four_decimals():
    nov = [r for r in _demo_records() if NOV[0] <= r.txn_date <= NOV[1]]
    s = _json(build_summary(nov, *NOV, 5))
    assert isinstance(s["savingsRate"], float)
    assert s["savingsRate"] == 0.2856  # 34,267.53 / 1,20,000 = 0.285562...
    c = _json(build_categories(nov, LOOKUP, *NOV, TxnType.EXPENSE))
    shares = [i["share"] for i in c["items"]]
    for x in shares:
        assert 0 <= x <= 1
        assert Decimal(repr(x)).as_tuple().exponent >= -4
    # Exactly 1 when summed as decimals (floats may print 0.9999999 if summed naively).
    assert sum(Decimal(repr(x)) for x in shares) == Decimal("1")


def test_negative_and_missing_savings_rate():
    recs = [
        TxnRecord(date(2026, 11, 1), TxnType.INCOME, Decimal("50000.00")),
        TxnRecord(date(2026, 11, 2), TxnType.EXPENSE, Decimal("65000.00")),
    ]
    assert _json(build_summary(recs, *NOV, 5))["savingsRate"] == -0.3
    assert _json(build_summary([], *NOV, 5))["savingsRate"] is None
    t = _json(build_trends(recs, NOV[0], 2))
    assert t["months"][0]["savingsRate"] is None  # October: no income


def test_large_and_negative_money_keep_two_places():
    recs = [
        TxnRecord(date(2026, 11, 1), TxnType.INCOME, Decimal("999999999999.99")),  # max allowed
        TxnRecord(date(2026, 11, 2), TxnType.EXPENSE, Decimal("1000.49")),
    ]
    s = _json(build_summary(recs, *NOV, 5))
    assert s["totalIncome"] == "999999999999.99"
    assert s["netSavings"] == "999999998999.50"  # exact; a float would lose the paise
    over = [
        TxnRecord(date(2026, 11, 1), TxnType.INCOME, Decimal("50000.00")),
        TxnRecord(date(2026, 11, 2), TxnType.EXPENSE, Decimal("50000.50")),
    ]
    assert _json(build_summary(over, *NOV, 5))["netSavings"] == "-0.50"


def test_ratio_json_schema_is_number_and_money_is_string(client):
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    assert schemas["SummaryOut"]["properties"]["totalIncome"]["type"] == "string"
    rate = schemas["SummaryOut"]["properties"]["savingsRate"]
    assert {s["type"] for s in rate["anyOf"]} == {"number", "null"}
    assert schemas["CategorySpendOut"]["properties"]["share"]["type"] == "number"
