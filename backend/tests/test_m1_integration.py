"""M1 recurring payments on real PostgreSQL (Neon TEST branch only).

These tests do NOT use the session-wide `migrated_engine` fixture (which downgrades and
re-creates the schema). They require the TEST database to already be at the code's head
revision and refuse to run otherwise; no migration or schema change is ever made here.
Each test runs inside a transaction that is rolled back; the concurrency test commits real
rows for one throwaway user and deletes exactly that user (and its rows, by cascade).
"""

import os
import threading
import uuid
from datetime import date
from decimal import Decimal

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.db.session import build_engine, get_db
from app.main import app
from app.models.enums import RecurringSource, TxnSource
from app.models.recurring import RecurringPayment
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.recurring import CandidateConfirm
from app.services import demo as demo_svc
from app.services import recurring as svc
from app.services.analytics import fetch_ledger
from tests.factories import cat_id, make_account, make_txn, make_user

pytestmark = pytest.mark.integration

URL = "/api/v1/recurring"
AS_OF = date(2026, 12, 2)
BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NETFLIX_DATES = [date(2026, m, 20) for m in range(6, 12)]  # 20 Jun .. 20 Nov


@pytest.fixture(scope="module")
def m1_engine():
    url = os.environ.get("DATABASE_URL")  # conftest replaced it with TEST_DATABASE_URL
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    head = ScriptDirectory.from_config(
        Config(os.path.join(BACKEND_DIR, "alembic.ini"))
    ).get_current_head()
    engine = build_engine(url)
    with engine.connect() as c:
        revision = c.scalar(text("SELECT version_num FROM alembic_version"))
    if revision != head:
        engine.dispose()
        pytest.exit(f"TEST database is at {revision}, expected {head}; no migrations are run")
    yield engine
    engine.dispose()


@pytest.fixture
def session(m1_engine):
    connection = m1_engine.connect()
    outer = connection.begin()
    s = Session(bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False)
    try:
        yield s
    finally:
        s.close()
        outer.rollback()
        connection.close()


@pytest.fixture
def api(session, monkeypatch):
    monkeypatch.setattr(svc, "today_ist", lambda: AS_OF)
    app.dependency_overrides[get_db] = lambda: session
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.pop(get_db, None)


def _netflix_history(session, user, amounts=None, **extra):
    txns = []
    for d, amount in zip(NETFLIX_DATES, amounts or ["649.00"] * 6, strict=True):
        t = make_txn(session, user, amount=amount, txn_date=d, category_slug="subscriptions",
                     merchant="Netflix", description="Netflix")  # fmt: skip
        for k, v in extra.items():
            setattr(t, k, v)
        txns.append(t)
    session.flush()
    return txns


NETFLIX_BODY = {
    "name": "Netflix", "kind": "subscription", "txnType": "expense", "amount": "649.00",
    "frequency": "monthly", "dayOfMonth": 20, "startDate": "2026-06-20", "merchant": "Netflix",
}  # fmt: skip


# ---------- 2. create, update, delete and confirm end to end ---------------------------------


def test_crud_end_to_end(api, session):
    user, auth = make_user(session, "m1.crud@example.in")
    account = make_account(session, user, "HDFC Card")
    body = {**NETFLIX_BODY, "categoryId": cat_id("subscriptions"), "accountId": str(account.id)}
    r = api.post(URL, json=body, headers=auth)
    assert r.status_code == 201, r.text
    created = r.json()
    assert created["nextDueDate"] == "2026-12-20" and created["source"] == "manual"
    row = session.get(RecurringPayment, uuid.UUID(created["id"]))
    assert (row.match_key, row.is_demo, row.user_id) == ("expense:netflix", False, user.id)
    assert row.amount == Decimal("649.00")

    items = api.get(URL, headers=auth).json()["items"]
    assert [i["id"] for i in items] == [created["id"]]

    r = api.patch(f"{URL}/{created['id']}", json={"amount": "799.00"}, headers=auth)
    assert r.status_code == 200 and r.json()["amount"] == "799.00"
    session.refresh(row)
    assert row.amount == Decimal("799.00") and row.match_key == "expense:netflix"

    bad = api.post(URL, json={**body, "categoryId": cat_id("salary")}, headers=auth)
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "CATEGORY_TYPE_MISMATCH"
    dup = api.post(URL, json={**body, "amount": "820.00"}, headers=auth)
    assert dup.status_code == 409
    assert dup.json()["error"]["details"]["recurringPaymentId"] == created["id"]

    assert api.delete(f"{URL}/{created['id']}", headers=auth).status_code == 204
    assert session.get(RecurringPayment, uuid.UUID(created["id"])) is None


def test_confirm_end_to_end_with_bills(api, session):
    user, auth = make_user(session, "m1.confirm@example.in")
    txns = _netflix_history(session, user)
    cands = api.get(f"{URL}/candidates", headers=auth).json()["items"]
    assert [(c["matchKey"], c["confidence"], c["isSubscription"]) for c in cands] == [
        ("expense:netflix", 1.0, True)
    ]
    r = api.post(f"{URL}/candidates/confirm", json={"matchKey": "expense:netflix"}, headers=auth)
    assert r.status_code == 201, r.text
    assert (r.json()["source"], r.json()["dayOfMonth"], r.json()["startDate"]) == (
        "detected", 20, "2026-06-20",
    )  # fmt: skip
    assert api.get(f"{URL}/candidates", headers=auth).json()["items"] == []
    bills = api.get(f"{URL}/upcoming", headers=auth).json()
    assert [(b["dueDate"], b["status"], b["paidTransactionId"]) for b in bills["items"]] == [
        ("2026-11-20", "paid", str(txns[-1].id)),
        ("2026-12-20", "scheduled", None),
    ]
    assert bills["totalDue"] == "649.00"


def test_reconfirm_detected_candidate_returns_existing_id(api, session):
    owner, owner_auth = make_user(session, "m1.reconfirm@example.test")
    _, foreign_auth = make_user(session, "m1.reconfirm-other@example.test")
    _netflix_history(session, owner)
    route = f"{URL}/candidates/confirm"
    request = {"matchKey": "expense:netflix"}

    created = api.post(route, json=request, headers=owner_auth)
    assert created.status_code == 201, created.text
    repeat = api.post(route, json=request, headers=owner_auth)
    assert repeat.status_code == 409
    assert repeat.json()["error"]["code"] == "RECURRING_ALREADY_TRACKED"
    assert repeat.json()["error"]["details"] == {"recurringPaymentId": created.json()["id"]}

    for key, auth in [(request["matchKey"], foreign_auth), ("expense:missing", owner_auth)]:
        missing = api.post(route, json={"matchKey": key}, headers=auth)
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "CANDIDATE_NOT_FOUND"
        assert missing.json()["error"]["details"] == {"matchKey": key}


def test_reconfirm_does_not_expose_hidden_demo_payment(api, session):
    owner, auth = make_user(session, "m1.reconfirm-demo@example.test")
    _netflix_history(session, owner, source=TxnSource.DEMO)
    route = f"{URL}/candidates/confirm"
    request = {"matchKey": "expense:netflix"}
    created = api.post(route, json=request, headers=auth)
    assert created.status_code == 201, created.text
    row = session.get(RecurringPayment, uuid.UUID(created.json()["id"]))
    assert row.is_demo and row.source == RecurringSource.DETECTED
    make_account(session, owner, "Real")
    hidden = api.post(route, json=request, headers=auth)
    assert hidden.status_code == 404
    assert hidden.json()["error"]["code"] == "CANDIDATE_NOT_FOUND"
    assert hidden.json()["error"]["details"] == request


def test_reconfirm_uses_exact_key_when_another_payment_owns_candidate_key(api, session):
    owner, auth = make_user(session, "m1.reconfirm-collision@example.test")
    _netflix_history(session, owner)
    manual = api.post(
        URL,
        json={**NETFLIX_BODY, "amount": "199.00", "dayOfMonth": 5, "startDate": "2026-06-05"},
        headers=auth,
    )
    assert manual.status_code == 201, manual.text
    route = f"{URL}/candidates/confirm"
    request = {"matchKey": "expense:netflix"}
    confirmed = api.post(route, json=request, headers=auth)
    assert confirmed.status_code == 201, confirmed.text
    detected = session.get(RecurringPayment, uuid.UUID(confirmed.json()["id"]))
    assert detected.match_key == "expense:netflix:d20"

    stale = api.post(route, json=request, headers=auth)
    assert stale.status_code == 404
    assert stale.json()["error"]["code"] == "CANDIDATE_NOT_FOUND"
    exact = api.post(route, json={"matchKey": detected.match_key}, headers=auth)
    assert exact.status_code == 409
    assert exact.json()["error"]["details"] == {"recurringPaymentId": confirmed.json()["id"]}


# ---------- 3. two simultaneous confirmations ------------------------------------------------


def test_two_simultaneous_confirmations(m1_engine):
    with Session(m1_engine) as s:
        user = User(email=f"m1-race-{uuid.uuid4().hex[:10]}@example.test",
                    password_hash="not-a-real-hash", full_name="M1 race")  # fmt: skip
        s.add(user)
        s.flush()
        for d in NETFLIX_DATES:
            s.add(Transaction(user_id=user.id, txn_type="expense", amount=Decimal("649.00"),
                              txn_date=d, description="Netflix", merchant="Netflix",
                              payment_mode="credit_card"))  # fmt: skip
        s.commit()
        user_id = user.id
    barrier = threading.Barrier(2)
    outcomes: list[object] = []

    def confirm():
        try:
            with Session(m1_engine) as s:
                s.execute(text("SET lock_timeout = '15s'"))
                barrier.wait(timeout=30)
                body = CandidateConfirm.model_validate({"matchKey": "expense:netflix"})
                p = svc.confirm_candidate(s, user_id, body, as_of=AS_OF)
                outcomes.append(("created", p.match_key))
        except AppError as exc:
            outcomes.append(("error", exc.status_code, exc.code))
        except BaseException as exc:  # reported by the assertion below
            outcomes.append(("unexpected", repr(exc)))

    try:
        threads = [threading.Thread(target=confirm) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=60)
        assert sorted(outcomes, key=str) == [
            ("created", "expense:netflix"),
            ("error", 409, "RECURRING_ALREADY_TRACKED"),
        ]
        with Session(m1_engine) as s:
            n = s.scalar(select(func.count()).select_from(RecurringPayment)
                         .where(RecurringPayment.user_id == user_id))  # fmt: skip
        assert n == 1
    finally:
        with Session(m1_engine) as s:  # remove only the user this test created (cascades)
            mine = User.email.like("m1-race-%@example.test")
            owned = s.scalar(select(User.id).where(User.id == user_id, mine))
            assert owned == user_id
            s.execute(delete(User).where(User.id == user_id))
            s.commit()
            assert s.scalar(select(func.count()).select_from(Transaction)
                            .where(Transaction.user_id == user_id)) == 0  # fmt: skip


# ---------- 4. delete keeps and unlinks transactions -----------------------------------------


def test_delete_preserves_and_unlinks_transactions(api, session):
    user, auth = make_user(session, "m1.delete@example.in")
    created = api.post(URL, json=NETFLIX_BODY, headers=auth).json()
    payment_id = uuid.UUID(created["id"])
    txns = _netflix_history(session, user, recurring_payment_id=payment_id)
    other = make_txn(session, user, merchant="Swiggy", txn_date=date(2026, 11, 3))
    assert api.delete(f"{URL}/{payment_id}", headers=auth).status_code == 204
    for t in [*txns, other]:
        session.refresh(t)
    assert all(t.recurring_payment_id is None for t in txns)  # kept and unlinked
    assert session.scalar(select(func.count()).select_from(Transaction)
                          .where(Transaction.user_id == user.id)) == 7  # fmt: skip


# ---------- 5. two-user isolation on every endpoint ------------------------------------------


def test_two_user_isolation(api, session):
    asha, a_auth = make_user(session, "m1.asha@example.in")
    _, r_auth = make_user(session, "m1.rohan@example.in")
    _netflix_history(session, asha)
    mine = api.post(URL, json={**NETFLIX_BODY, "merchant": "Hotstar", "name": "Hotstar"},
                    headers=a_auth).json()  # fmt: skip
    assert len(api.get(f"{URL}/candidates", headers=a_auth).json()["items"]) == 1

    assert api.get(URL, headers=r_auth).json() == {"items": [], "alerts": []}
    assert api.get(f"{URL}/candidates", headers=r_auth).json()["items"] == []
    assert api.get(f"{URL}/upcoming", headers=r_auth).json()["items"] == []
    r = api.post(f"{URL}/candidates/confirm", json={"matchKey": "expense:netflix"}, headers=r_auth)
    assert r.status_code == 404 and r.json()["error"]["code"] == "CANDIDATE_NOT_FOUND"
    for resp in (api.patch(f"{URL}/{mine['id']}", json={"name": "x"}, headers=r_auth),
                 api.delete(f"{URL}/{mine['id']}", headers=r_auth)):  # fmt: skip
        assert resp.status_code == 404 and resp.json()["error"]["code"] == "RECURRING_NOT_FOUND"
    # Rohan may track the same merchant himself: no cross-user duplicate
    assert api.post(URL, json=NETFLIX_BODY, headers=r_auth).status_code == 201
    assert api.get(URL, headers=a_auth).json()["items"][0]["name"] == "Hotstar"


# ---------- 6. detection and bills on real demo data -----------------------------------------


def test_demo_data_detection_and_bills(api, session, monkeypatch):
    monkeypatch.setattr(
        demo_svc, "get_settings",
        lambda: Settings(_env_file=None, environment="development", jwt_secret_key="x" * 40),
    )  # fmt: skip
    user, auth = make_user(session, "m1.demo@example.in")
    demo_svc.load_demo_data(session, user.id, AS_OF)
    listed = api.get(URL, headers=auth).json()
    assert len(listed["items"]) == 7
    assert [(a["code"], a["severity"]) for a in listed["alerts"]] == [
        ("RECURRING_AMOUNT_CHANGED", "info")
    ]  # the variable electricity bill
    assert api.get(f"{URL}/candidates", headers=auth).json()["items"] == []  # all linked
    bills = api.get(f"{URL}/upcoming", headers=auth).json()["items"]
    assert len(bills) == 14
    assert sum(b["status"] == "paid" for b in bills) == 7
    assert {b["status"] for b in bills if b["dueDate"] > "2026-12-02"} <= {"due_soon", "scheduled"}

    # unlink everything: detection must find exactly the 7 demo payments
    session.execute(text("UPDATE transactions SET recurring_payment_id = NULL WHERE user_id = :u"),
                    {"u": user.id})  # fmt: skip
    session.execute(delete(RecurringPayment).where(RecurringPayment.user_id == user.id))
    session.flush()
    found = api.get(f"{URL}/candidates", headers=auth).json()["items"]
    assert len(found) == 7
    assert {c["suggestedKind"] for c in found} == {"salary", "rent", "emi", "sip", "bill",
                                                   "subscription"}  # fmt: skip


# ---------- 7. constraints and the real queries ----------------------------------------------


def test_match_key_and_source_constraints(api, session):
    user, auth = make_user(session, "m1.keys@example.in")
    first = api.post(URL, json=NETFLIX_BODY, headers=auth).json()
    second = api.post(URL, json={**NETFLIX_BODY, "amount": "199.00", "dayOfMonth": 5},
                      headers=auth).json()  # fmt: skip
    keys = dict(session.execute(select(RecurringPayment.id, RecurringPayment.match_key)
                                .where(RecurringPayment.user_id == user.id)).all())  # fmt: skip
    assert keys[uuid.UUID(first["id"])] == "expense:netflix"
    assert keys[uuid.UUID(second["id"])] == "expense:netflix:d05"

    duplicate_key = pytest.raises(IntegrityError, match="uq_recurring_payments_user_match_key")
    with duplicate_key, session.begin_nested():
        session.add(RecurringPayment(
                user_id=user.id, name="Dup", kind="subscription", txn_type="expense",
                amount=Decimal("1.00"), frequency="monthly", start_date=date(2026, 1, 1),
                match_key="expense:netflix"))  # fmt: skip
        session.flush()
    bad_source = pytest.raises(IntegrityError, match="ck_recurring_payments_source")
    with bad_source, session.begin_nested():
        session.execute(text(
                "UPDATE recurring_payments SET source = 'imported' WHERE id = :i"),
                {"i": first["id"]})  # fmt: skip
    row = session.get(RecurringPayment, uuid.UUID(first["id"]))
    assert row.source.value == "manual"


def test_real_ledger_and_tracked_queries(session):
    asha, _ = make_user(session, "m1.ledger.a@example.in")
    rohan, _ = make_user(session, "m1.ledger.r@example.in")
    mine = _netflix_history(session, asha)
    make_txn(session, rohan, merchant="Netflix", txn_date=date(2026, 11, 20))
    ledger = fetch_ledger(session, asha.id, date(2026, 6, 1), AS_OF)
    assert [r.id for r in ledger] == [t.id for t in mine]  # only Asha's, ordered by date
    assert all(r.merchant == "Netflix" and r.payment_mode is not None for r in ledger)
    assert ledger[0].amount == Decimal("649.00")
    assert svc._tracked_rows(session, rohan.id) == []
