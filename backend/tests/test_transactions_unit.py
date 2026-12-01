"""Transactions, categories and accounts: everything verifiable without a database.

Covers request validation, the error envelope, auth requirements and, by compiling the SQL
the service layer builds, that every query is scoped to the current user.
"""

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.api.deps import get_current_user
from app.core.time import today_ist
from app.db.session import get_db
from app.main import app
from app.models.enums import TxnType
from app.schemas.transaction import TransactionCreate, TransactionOut, TransactionUpdate
from app.services import reference_data
from app.services import transactions as svc

USER_A = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")

VALID = {
    "txnType": "expense",
    "amount": "649.00",
    "txnDate": "2026-11-15",
    "description": "Swiggy order",
    "paymentMode": "upi",
}


def _sql(stmt) -> str:
    return str(stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))


# ---------- schema validation -----------------------------------------------------------


def test_create_valid_minimal():
    t = TransactionCreate(**VALID)
    assert t.amount == Decimal("649.00")
    assert t.merchant is None and t.category_id is None


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("amount", 649.0),  # float
        ("amount", "0"),
        ("amount", "-10.00"),
        ("amount", "1.005"),
        ("txnType", "spending"),
        ("paymentMode", "paytm"),
        ("description", "   "),
        ("txnDate", "1999-12-31"),
        ("txnDate", (today_ist() + timedelta(days=1)).isoformat()),
    ],
)
def test_create_rejects_bad_values(field, value):
    with pytest.raises(ValidationError):
        TransactionCreate(**{**VALID, field: value})


def test_create_rejects_unknown_fields():
    with pytest.raises(ValidationError):
        TransactionCreate(**VALID, user_id=str(USER_A))  # cannot set owner from the body


def test_create_trims_and_blanks_optional_text():
    t = TransactionCreate(**VALID, merchant="  Swiggy ", notes="   ")
    assert t.merchant == "Swiggy"
    assert t.notes is None


def test_today_is_allowed():
    assert TransactionCreate(**{**VALID, "txnDate": today_ist().isoformat()})


def test_update_partial_and_nullable_fields():
    u = TransactionUpdate(categoryId=None, notes="paid via GPay")
    # Internally the service sees Python (snake_case) names.
    assert u.model_dump(exclude_unset=True) == {"category_id": None, "notes": "paid via GPay"}


@pytest.mark.parametrize("field", ["amount", "txnType", "txnDate", "description"])
def test_update_rejects_null_for_required_fields(field):
    with pytest.raises(ValidationError):
        TransactionUpdate(**{field: None})


def test_transaction_out_serialises_money_as_string():
    now = "2026-11-15T10:00:00Z"
    out = TransactionOut(
        id=uuid.uuid4(),
        txn_type=TxnType.EXPENSE,
        amount=Decimal("1234.5"),
        txn_date=date(2026, 11, 15),
        description="x",
        merchant=None,
        category=None,
        account_id=None,
        payment_mode="upi",
        reference=None,
        notes=None,
        source="manual",
        recurring_payment_id=None,
        created_at=now,
        updated_at=now,
    )
    assert '"amount":"1234.50"' in out.model_dump_json()


# ---------- query scoping (compiled SQL) -------------------------------------------------


def test_list_query_is_scoped_and_ordered():
    sql = _sql(svc.list_query(USER_A, svc.TransactionFilters()))
    assert f"transactions.user_id = '{USER_A}'" in sql.replace("::UUID", "")
    assert "ORDER BY transactions.txn_date DESC, transactions.created_at DESC" in sql


def test_count_query_is_scoped():
    sql = _sql(svc.count_query(USER_A, svc.TransactionFilters()))
    assert "count(*)" in sql
    assert "transactions.user_id =" in sql


def test_filters_are_applied():
    cat = uuid.uuid4()
    f = svc.TransactionFilters(
        date_from=date(2026, 10, 1),
        date_to=date(2026, 10, 31),
        category_ids=(cat,),
        txn_type=TxnType.EXPENSE,
        search="50%_off",
    )
    sql = _sql(svc.list_query(USER_A, f))
    assert "transactions.txn_date >= '2026-10-01'" in sql
    assert "transactions.txn_date <= '2026-10-31'" in sql
    assert "transactions.category_id IN" in sql
    assert "transactions.txn_type = 'expense'" in sql
    # LIKE wildcards in user input are escaped (the compiler renders % as %%)
    assert r"ILIKE '%%50\%%\_off%%' ESCAPE" in sql
    assert "transactions.user_id =" in sql


def test_categories_query_shows_system_and_own_only():
    sql = _sql(reference_data.categories_query(USER_A))
    assert "categories.user_id IS NULL OR categories.user_id =" in sql


def test_accounts_query_is_scoped():
    assert "accounts.user_id =" in _sql(reference_data.accounts_query(USER_A))


def test_invalid_date_range_raises():
    from app.core.errors import AppError

    with pytest.raises(AppError) as exc:
        svc.validate_date_range(date(2026, 11, 30), date(2026, 11, 1))
    assert exc.value.code == "INVALID_DATE_RANGE"


# ---------- HTTP layer without a database ------------------------------------------------


class _FakeUser:
    id = USER_A


@pytest.fixture
def authed_client(client):
    """Auth passes and the DB session is a dummy: only requests rejected before reaching the
    database are meaningful here."""
    app.dependency_overrides[get_current_user] = lambda: _FakeUser()
    app.dependency_overrides[get_db] = lambda: None
    yield client
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(get_db, None)


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/v1/transactions"),
        ("post", "/api/v1/transactions"),
        ("get", f"/api/v1/transactions/{uuid.uuid4()}"),
        ("patch", f"/api/v1/transactions/{uuid.uuid4()}"),
        ("delete", f"/api/v1/transactions/{uuid.uuid4()}"),
        ("get", "/api/v1/categories"),
        ("get", "/api/v1/accounts"),
    ],
)
def test_endpoints_require_auth(client, method, path):
    app.dependency_overrides[get_db] = lambda: None
    try:
        r = getattr(client, method)(path)
    finally:
        app.dependency_overrides.pop(get_db, None)
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "NOT_AUTHENTICATED"


@pytest.mark.parametrize(
    "query",
    ["page=0", "pageSize=101", "dateFrom=2026-13-01", "categoryId=not-a-uuid", "txnType=x"],
)
def test_list_rejects_bad_query(authed_client, query):
    r = authed_client.get(f"/api/v1/transactions?{query}")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_list_rejects_inverted_date_range(authed_client):
    r = authed_client.get("/api/v1/transactions?dateFrom=2026-11-30&dateTo=2026-11-01")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "INVALID_DATE_RANGE"


def test_create_rejects_float_amount_over_http(authed_client):
    r = authed_client.post("/api/v1/transactions", json={**VALID, "amount": 649.5})
    assert r.status_code == 422
    assert r.json()["error"]["details"][0]["field"] == "body.amount"


def test_get_rejects_non_uuid_id(authed_client):
    assert authed_client.get("/api/v1/transactions/123").status_code == 422


def test_openapi_documents_new_endpoints(client):
    spec = client.get("/openapi.json").json()
    for path in (
        "/api/v1/transactions",
        "/api/v1/transactions/{txn_id}",
        "/api/v1/categories",
        "/api/v1/accounts",
    ):
        assert path in spec["paths"]
    amount = spec["components"]["schemas"]["TransactionOut"]["properties"]["amount"]
    assert amount["type"] == "string"
