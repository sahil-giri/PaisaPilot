"""Transactions, categories and accounts against real PostgreSQL (TEST_DATABASE_URL)."""

from datetime import date

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.enums import PaymentMode, TxnType
from app.models.transaction import Transaction
from tests.factories import (
    cat_id,
    make_account,
    make_custom_category,
    make_txn,
    make_user,
    random_id,
)

pytestmark = pytest.mark.integration

BASE = "/api/v1/transactions"


def _body(**overrides):
    body = {
        "txnType": "expense",
        "amount": "649.00",
        "txnDate": "2026-11-15",
        "description": "Swiggy order",
        "merchant": "Swiggy",
        "paymentMode": "upi",
        "categoryId": cat_id("food_delivery"),
    }
    body.update(overrides)
    return body


@pytest.fixture
def asha(db_session):
    return make_user(db_session, "asha@example.in", "Asha Iyer")


@pytest.fixture
def rohan(db_session):
    return make_user(db_session, "rohan@example.in", "Rohan Mehta")


# ---------- CRUD ----------------------------------------------------------------------


def test_create_and_get(db_client, asha):
    _, auth = asha
    r = db_client.post(BASE, json=_body(), headers=auth)
    assert r.status_code == 201, r.text
    created = r.json()
    assert created["amount"] == "649.00"
    assert created["category"]["slug"] == "food_delivery"
    assert created["source"] == "manual"

    got = db_client.get(f"{BASE}/{created['id']}", headers=auth)
    assert got.status_code == 200
    assert got.json() == created


def test_patch_and_delete(db_client, asha):
    _, auth = asha
    txn = db_client.post(BASE, json=_body(), headers=auth).json()
    r = db_client.patch(
        f"{BASE}/{txn['id']}", json={"amount": "700.50", "notes": "split with Rohan"}, headers=auth
    )
    assert r.status_code == 200, r.text
    assert r.json()["amount"] == "700.50"
    assert r.json()["notes"] == "split with Rohan"
    assert r.json()["description"] == "Swiggy order"  # untouched

    assert db_client.delete(f"{BASE}/{txn['id']}", headers=auth).status_code == 204
    assert db_client.get(f"{BASE}/{txn['id']}", headers=auth).status_code == 404


def test_patch_clears_category(db_client, asha):
    _, auth = asha
    txn = db_client.post(BASE, json=_body(), headers=auth).json()
    r = db_client.patch(f"{BASE}/{txn['id']}", json={"categoryId": None}, headers=auth)
    assert r.json()["category"] is None


def test_category_type_mismatch_rejected(db_client, asha):
    _, auth = asha
    r = db_client.post(BASE, json=_body(categoryId=cat_id("salary")), headers=auth)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "CATEGORY_TYPE_MISMATCH"


def test_patch_type_change_must_match_existing_category(db_client, asha):
    _, auth = asha
    txn = db_client.post(BASE, json=_body(), headers=auth).json()
    r = db_client.patch(f"{BASE}/{txn['id']}", json={"txnType": "income"}, headers=auth)
    assert r.json()["error"]["code"] == "CATEGORY_TYPE_MISMATCH"
    r = db_client.patch(
        f"{BASE}/{txn['id']}",
        json={"txnType": "income", "categoryId": cat_id("refunds_cashback")},
        headers=auth,
    )
    assert r.status_code == 200
    assert r.json()["txnType"] == "income"


def test_unknown_category_or_account_is_404(db_client, asha):
    _, auth = asha
    r = db_client.post(BASE, json=_body(categoryId=random_id()), headers=auth)
    assert r.json()["error"]["code"] == "CATEGORY_NOT_FOUND"
    r = db_client.post(BASE, json=_body(accountId=random_id()), headers=auth)
    assert r.json()["error"]["code"] == "ACCOUNT_NOT_FOUND"


def test_own_account_and_custom_category_accepted(db_client, db_session, asha):
    user, auth = asha
    acc = make_account(db_session, user)
    cat = make_custom_category(db_session, user)
    r = db_client.post(
        BASE, json=_body(accountId=str(acc.id), categoryId=str(cat.id)), headers=auth
    )
    assert r.status_code == 201, r.text
    assert r.json()["accountId"] == str(acc.id)


# ---------- list: pagination & filters ------------------------------------------------


def test_pagination_is_stable_and_complete(db_client, db_session, asha):
    user, auth = asha
    for day in range(1, 26):
        make_txn(db_session, user, txn_date=date(2026, 10, day), description=f"d{day}")
    seen = []
    for page in (1, 2, 3):
        r = db_client.get(f"{BASE}?page={page}&pageSize=10", headers=auth).json()
        assert r["totalItems"] == 25 and r["totalPages"] == 3
        seen += [t["description"] for t in r["items"]]
    assert seen == [f"d{d}" for d in range(25, 0, -1)]
    empty = db_client.get(f"{BASE}?page=4&pageSize=10", headers=auth).json()
    assert empty["items"] == []


def test_filters(db_client, db_session, asha):
    user, auth = asha
    make_txn(db_session, user, txn_date=date(2026, 9, 30), merchant="BigBasket")
    make_txn(db_session, user, txn_date=date(2026, 10, 5), merchant="BigBasket")
    make_txn(
        db_session,
        user,
        txn_date=date(2026, 10, 6),
        category_slug="food_delivery",
        merchant="Zomato",
    )
    make_txn(
        db_session,
        user,
        txn_type=TxnType.INCOME,
        category_slug="salary",
        amount="120000.00",
        txn_date=date(2026, 10, 1),
    )

    def count(q):
        return db_client.get(f"{BASE}?{q}", headers=auth).json()["totalItems"]

    assert count("dateFrom=2026-10-01&dateTo=2026-10-31") == 3
    assert count(f"categoryId={cat_id('groceries')}") == 2
    assert count(f"categoryId={cat_id('groceries')}&categoryId={cat_id('food_delivery')}") == 3
    assert count("txnType=income") == 1
    assert count("txnType=expense") == 3
    assert count("search=bigbas") == 2


# ---------- isolation ------------------------------------------------------------------


def test_users_cannot_see_or_touch_each_others_transactions(db_client, db_session, asha, rohan):
    a_user, a_auth = asha
    _, r_auth = rohan
    txn = make_txn(db_session, a_user)

    assert db_client.get(BASE, headers=r_auth).json()["totalItems"] == 0
    for method, kwargs in [
        ("get", {}),
        ("patch", {"json": {"amount": "1.00"}}),
        ("delete", {}),
    ]:
        r = getattr(db_client, method)(f"{BASE}/{txn.id}", headers=r_auth, **kwargs)
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "TRANSACTION_NOT_FOUND"
    # untouched for the owner
    assert db_client.get(f"{BASE}/{txn.id}", headers=a_auth).json()["amount"] == "100.00"


def test_cannot_reference_another_users_account_or_category(db_client, db_session, asha, rohan):
    a_user, _ = asha
    _, r_auth = rohan
    acc = make_account(db_session, a_user)
    cat = make_custom_category(db_session, a_user)
    r = db_client.post(BASE, json=_body(accountId=str(acc.id)), headers=r_auth)
    assert r.json()["error"]["code"] == "ACCOUNT_NOT_FOUND"
    r = db_client.post(BASE, json=_body(categoryId=str(cat.id)), headers=r_auth)
    assert r.json()["error"]["code"] == "CATEGORY_NOT_FOUND"


def test_database_rejects_cross_user_account_reference(db_session, asha, rohan):
    """Composite FK: even code that bypasses the service layer can't link to another user's
    account."""
    a_user, _ = asha
    r_user, _ = rohan
    acc = make_account(db_session, a_user)
    db_session.add(
        Transaction(
            user_id=r_user.id,
            account_id=acc.id,
            txn_type=TxnType.EXPENSE,
            amount="10.00",
            txn_date=date(2026, 11, 1),
            description="sneaky",
            payment_mode=PaymentMode.UPI,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_categories_and_accounts_endpoints_are_scoped(db_client, db_session, asha, rohan):
    a_user, a_auth = asha
    _, r_auth = rohan
    make_account(db_session, a_user, "Asha Savings")
    make_custom_category(db_session, a_user, "pets")

    a_cats = db_client.get("/api/v1/categories", headers=a_auth).json()["items"]
    r_cats = db_client.get("/api/v1/categories", headers=r_auth).json()["items"]
    assert len(a_cats) == 34 and len(r_cats) == 33  # 33 system categories since 0003
    assert "pets" not in {c["slug"] for c in r_cats}
    assert all(c["isSystem"] for c in r_cats)

    expense_only = db_client.get("/api/v1/categories?kind=expense", headers=r_auth).json()
    assert {c["kind"] for c in expense_only["items"]} == {"expense"}

    assert len(db_client.get("/api/v1/accounts", headers=a_auth).json()["items"]) == 1
    assert db_client.get("/api/v1/accounts", headers=r_auth).json()["items"] == []
