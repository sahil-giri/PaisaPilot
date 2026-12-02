"""M0 on real PostgreSQL (the Neon TEST branch only): profile upsert, accounts, migration 0003
constraints, concurrency, and the 0003 downgrade guard.

Most tests use the rolled-back `db_session`. Tests that need real commits or separate
connections (concurrency, downgrade) create throwaway users through `committed_user` and
delete them afterwards; every child row goes with the user (ON DELETE CASCADE).
"""

import os
import threading
import time
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, delete, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.account import Account
from app.models.budget import Budget
from app.models.enums import (
    AccountType,
    Frequency,
    PaymentMode,
    RecurringKind,
    RecurringSource,
    TxnType,
)
from app.models.profile import FinancialProfile
from app.models.recurring import RecurringPayment
from app.models.system_categories import SYSTEM_CATEGORIES_BY_SLUG
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.account import AccountUpdate
from app.schemas.profile import ProfileUpdate
from app.services import accounts as account_svc
from app.services import profile as profile_svc
from tests.factories import make_account, make_user

pytestmark = pytest.mark.integration

BANK_CHARGES = SYSTEM_CATEGORIES_BY_SLUG["bank_charges"].id
ACCOUNTS = "/api/v1/accounts"
PROFILE = "/api/v1/profile"
BACKEND_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture
def asha(db_session):
    return make_user(db_session, "asha.m0@example.in", "Asha Iyer")


@pytest.fixture
def rohan(db_session):
    return make_user(db_session, "rohan.m0@example.in", "Rohan Mehta")


@pytest.fixture
def committed_user(migrated_engine: Engine):
    """Creates real, committed users; deletes them (and all their rows) afterwards."""
    created: list[uuid.UUID] = []

    def _make(label: str) -> uuid.UUID:
        with Session(migrated_engine) as s:
            user = User(
                email=f"m0-{label}-{uuid.uuid4().hex[:10]}@example.test",
                password_hash="not-a-real-hash",
                full_name="M0 integration",
            )
            s.add(user)
            s.commit()
            created.append(user.id)
            return user.id

    yield _make
    with Session(migrated_engine) as s:
        s.execute(delete(User).where(User.id.in_(created)))
        s.commit()
        assert s.scalar(select(User.id).where(User.id.in_(created))) is None


def _alembic_config() -> Config:
    # conftest has already replaced DATABASE_URL with TEST_DATABASE_URL (guard unchanged).
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.attributes["database_url"] = os.environ["DATABASE_URL"]
    cfg.attributes["configure_logger"] = False
    return cfg


def _schema_state(engine: Engine) -> dict:
    with engine.connect() as c:
        return {
            "revision": c.execute(text("SELECT version_num FROM alembic_version")).scalar(),
            "columns": c.execute(text(
                "SELECT table_name, column_name, data_type, is_nullable, column_default, "
                "numeric_precision, numeric_scale FROM information_schema.columns "
                "WHERE table_schema = 'public' ORDER BY 1, 2")).all(),
            "constraints": c.execute(text(
                "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid) "
                "FROM pg_constraint WHERE connamespace = 'public'::regnamespace "
                "ORDER BY 1, 2")).all(),
            "indexes": c.execute(text(
                "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public' "
                "ORDER BY 1")).all(),
            "categories": c.execute(text(
                'SELECT id, slug, name, kind, "group", is_essential FROM categories '
                "WHERE user_id IS NULL ORDER BY id")).all(),
        }  # fmt: skip


def _columns(state: dict) -> set[tuple[str, str]]:
    return {(r[0], r[1]) for r in state["columns"]}


M0_COLUMNS = {
    ("accounts", "current_balance"),
    ("accounts", "balance_as_of"),
    ("financial_profiles", "low_balance_threshold"),
    ("recurring_payments", "source"),
    ("recurring_payments", "match_key"),
}


# ---------- profile (rolled back) ---------------------------------------------------------


def test_profile_get_defaults_then_put_201_then_200(db_client, asha):
    _, auth = asha
    r = db_client.get(PROFILE, headers=auth)
    assert r.status_code == 200 and r.json()["exists"] is False

    r1 = db_client.put(
        PROFILE, json={"monthlyIncome": "120000.00", "lowBalanceThreshold": "10000.00"},
        headers=auth,
    )  # fmt: skip
    assert r1.status_code == 201, r1.text
    assert r1.json()["monthlyIncome"] == "120000.00"
    assert r1.json()["lowBalanceThreshold"] == "10000.00"

    r2 = db_client.put(PROFILE, json={"monthlyIncome": "99999999999.99"}, headers=auth)
    assert r2.status_code == 200, r2.text
    body = r2.json()
    assert body["monthlyIncome"] == "99999999999.99"  # numeric(14,2) round trip is exact
    assert body["lowBalanceThreshold"] is None  # PUT replaces the whole profile
    assert body["createdAt"] == r1.json()["createdAt"]

    got = db_client.get(PROFILE, headers=auth).json()
    assert got == body


def test_profile_is_per_user(db_client, asha, rohan):
    _, a_auth = asha
    _, r_auth = rohan
    assert db_client.put(PROFILE, json={"dependents": 2}, headers=a_auth).status_code == 201
    assert db_client.get(PROFILE, headers=r_auth).json()["exists"] is False
    assert db_client.put(PROFILE, json={"dependents": 1}, headers=r_auth).status_code == 201
    assert db_client.get(PROFILE, headers=a_auth).json()["dependents"] == 2


def test_profile_threshold_check_constraint(db_session, asha):
    user, _ = asha
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.add(FinancialProfile(user_id=user.id, low_balance_threshold=Decimal("-1.00")))
        db_session.flush()


# ---------- profile (committed: real transactions) ----------------------------------------


def test_profile_update_preserves_identity_and_is_demo(migrated_engine, committed_user):
    uid = committed_user("profile-keep")
    with Session(migrated_engine) as s:
        _, inserted = profile_svc.upsert_profile(s, uid, ProfileUpdate.model_validate({}))
        assert inserted is True
        first = s.execute(
            select(
                FinancialProfile.id, FinancialProfile.created_at, FinancialProfile.updated_at
            ).where(FinancialProfile.user_id == uid)
        ).one()
        s.execute(text("UPDATE financial_profiles SET is_demo = true WHERE user_id = :u"),
                  {"u": uid})  # fmt: skip
        s.commit()
    with Session(migrated_engine) as s:
        out, inserted = profile_svc.upsert_profile(
            s, uid, ProfileUpdate.model_validate({"monthlyIncome": "85000.00"})
        )
        assert inserted is False
        row = s.execute(
            select(FinancialProfile).where(FinancialProfile.user_id == uid)
        ).scalar_one()
        assert row.id == first.id and row.created_at == first.created_at
        assert row.updated_at > first.updated_at
        assert row.is_demo is True  # the upsert never touches is_demo
        assert out.monthly_income == Decimal("85000.00")


def test_concurrent_first_puts_give_one_insert_and_one_update(migrated_engine, committed_user):
    uid = committed_user("profile-race")
    barrier = threading.Barrier(2)
    inserted_flags: list[bool] = []
    errors: list[BaseException] = []

    def worker(income: str) -> None:
        try:
            with Session(migrated_engine) as s:
                s.execute(text("SET lock_timeout = '15s'"))
                barrier.wait(timeout=30)
                _, inserted = profile_svc.upsert_profile(
                    s, uid, ProfileUpdate.model_validate({"monthlyIncome": income})
                )
                inserted_flags.append(inserted)
        except BaseException as exc:  # reported below
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(a,)) for a in ("50000.00", "60000.00")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert not errors, errors
    assert sorted(inserted_flags) == [False, True]  # exactly one 201 and one 200
    with Session(migrated_engine) as s:
        n = s.scalar(text("SELECT count(*) FROM financial_profiles WHERE user_id = :u"), {"u": uid})
    assert n == 1


# ---------- accounts (rolled back) ---------------------------------------------------------


def test_account_create_patch_and_list(db_client, asha):
    _, auth = asha
    r = db_client.post(
        ACCOUNTS,
        json={"name": "SBI Card", "accountType": "credit_card", "last4": "9876",
              "currentBalance": "-12345.67", "balanceAsOf": "2026-11-30"},
        headers=auth,
    )  # fmt: skip
    assert r.status_code == 201, r.text
    acc = r.json()
    assert acc["currentBalance"] == "-12345.67" and acc["balanceAsOf"] == "2026-11-30"

    p = db_client.patch(f"{ACCOUNTS}/{acc['id']}", json={"name": "SBI SimplyCLICK"}, headers=auth)
    assert p.status_code == 200, p.text
    assert p.json()["name"] == "SBI SimplyCLICK"
    assert p.json()["currentBalance"] == "-12345.67"  # untouched fields kept

    p = db_client.patch(
        f"{ACCOUNTS}/{acc['id']}",
        json={"currentBalance": "999999999999.99", "balanceAsOf": "2026-12-01"}, headers=auth,
    )  # fmt: skip
    assert p.status_code == 200 and p.json()["currentBalance"] == "999999999999.99"

    items = db_client.get(ACCOUNTS, headers=auth).json()["items"]
    assert [i["id"] for i in items] == [acc["id"]]
    assert items[0]["currentBalance"] == "999999999999.99"
    assert items[0]["balanceAsOf"] == "2026-12-01"


def test_account_negative_balance_rules_on_postgres(db_client, asha):
    _, auth = asha
    r = db_client.post(
        ACCOUNTS,
        json={"name": "Wallet", "accountType": "wallet", "currentBalance": "-1.00",
              "balanceAsOf": "2026-12-01"},
        headers=auth,
    )  # fmt: skip
    assert r.status_code == 422 and r.json()["error"]["code"] == "NEGATIVE_BALANCE_NOT_ALLOWED"
    assert db_client.get(ACCOUNTS, headers=auth).json()["items"] == []

    card = db_client.post(
        ACCOUNTS,
        json={"name": "Card", "accountType": "credit_card", "currentBalance": "-500.00",
              "balanceAsOf": "2026-12-01"},
        headers=auth,
    ).json()  # fmt: skip
    r = db_client.patch(f"{ACCOUNTS}/{card['id']}", json={"accountType": "savings"}, headers=auth)
    assert r.status_code == 422 and r.json()["error"]["code"] == "NEGATIVE_BALANCE_NOT_ALLOWED"
    assert db_client.get(ACCOUNTS, headers=auth).json()["items"][0]["accountType"] == "credit_card"


def test_other_users_account_is_404_and_unchanged(db_client, db_session, asha, rohan):
    a_user, _ = asha
    _, r_auth = rohan
    acc = make_account(db_session, a_user, "Asha Savings")
    r = db_client.patch(f"{ACCOUNTS}/{acc.id}", json={"name": "Hijacked"}, headers=r_auth)
    assert r.status_code == 404
    assert r.json()["error"] == {
        "code": "ACCOUNT_NOT_FOUND",
        "message": "Account not found",
        "details": None,
    }
    db_session.refresh(acc)
    assert acc.name == "Asha Savings"
    assert db_client.get(ACCOUNTS, headers=r_auth).json()["items"] == []


def test_real_account_hides_demo_account_from_patch(db_client, db_session, asha):
    user, auth = asha
    demo = make_account(db_session, user, "Demo Savings")
    demo.is_demo = True
    db_session.flush()
    demo_id = demo.id
    before = {column.key: getattr(demo, column.key) for column in Account.__table__.columns}

    created = db_client.post(ACCOUNTS, json={"name": "Cash", "accountType": "cash"}, headers=auth)
    assert created.status_code == 201
    real = db_session.get(Account, uuid.UUID(created.json()["id"]))
    assert real.is_demo is False

    response = db_client.patch(
        f"{ACCOUNTS}/{demo_id}", json={"name": "Changed", "isActive": False}, headers=auth
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "ACCOUNT_NOT_FOUND"
    db_session.expire_all()
    saved = db_session.get(Account, demo_id)
    assert saved is not None and saved.is_demo is True
    assert {
        column.key: getattr(saved, column.key) for column in Account.__table__.columns
    } == before


def test_demo_only_account_can_be_edited_without_becoming_real(db_client, db_session, asha):
    user, auth = asha
    demo = make_account(db_session, user, "Demo Savings")
    demo.is_demo = True
    db_session.flush()

    response = db_client.patch(
        f"{ACCOUNTS}/{demo.id}", json={"name": "Edited demo", "isActive": False}, headers=auth
    )
    assert response.status_code == 200, response.text
    db_session.refresh(demo)
    assert (demo.name, demo.is_active, demo.is_demo) == ("Edited demo", False, True)


@pytest.mark.parametrize(
    "balance,as_of", [(Decimal("10.00"), None), (None, date(2026, 12, 1))]
)  # fmt: skip
def test_balance_pair_check_constraint(db_session, asha, balance, as_of):
    user, _ = asha
    with pytest.raises(IntegrityError, match="ck_accounts_balance_pair"), db_session.begin_nested():
        db_session.add(
            Account(user_id=user.id, name="X", account_type=AccountType.SAVINGS,
                    current_balance=balance, balance_as_of=as_of)
        )  # fmt: skip
        db_session.flush()


def _recurring(user_id, **over) -> RecurringPayment:
    values = {
        "user_id": user_id, "name": "Netflix", "kind": RecurringKind.SUBSCRIPTION,
        "txn_type": TxnType.EXPENSE, "amount": Decimal("649.00"),
        "frequency": Frequency.MONTHLY, "start_date": date(2026, 1, 5),
    }  # fmt: skip
    values.update(over)
    return RecurringPayment(**values)


def test_recurring_source_default_and_match_key_unique_per_user(db_session, asha, rohan):
    a_user, _ = asha
    r_user, _ = rohan
    plain = _recurring(a_user.id)
    db_session.add(plain)
    db_session.flush()
    db_session.refresh(plain)
    assert plain.source == RecurringSource.MANUAL and plain.match_key is None

    db_session.add(_recurring(a_user.id, match_key="expense|netflix"))
    db_session.add(_recurring(r_user.id, match_key="expense|netflix"))  # other user: fine
    db_session.add(_recurring(a_user.id, name="Second manual"))  # NULL keys never clash
    db_session.flush()
    duplicate = pytest.raises(IntegrityError, match="uq_recurring_payments_user_match_key")
    with duplicate, db_session.begin_nested():
        db_session.add(_recurring(a_user.id, name="Dup", match_key="expense|netflix"))
        db_session.flush()
    bad_source = text(
        "INSERT INTO recurring_payments (id, user_id, name, kind, txn_type, amount, "
        "frequency, start_date, source) VALUES (gen_random_uuid(), :u, 'x', "
        "'bill', 'expense', 1, 'monthly', DATE '2026-01-01', 'imported')"
    )
    rejected = pytest.raises(IntegrityError, match="ck_recurring_payments_source")
    with rejected, db_session.begin_nested():
        db_session.execute(bad_source, {"u": a_user.id})


def test_bank_charges_category_present(db_session):
    row = db_session.execute(
        text('SELECT slug, name, kind, "group", is_essential, user_id FROM categories '
             "WHERE id = :i"), {"i": BANK_CHARGES}
    ).one()  # fmt: skip
    assert tuple(row) == ("bank_charges", "Fees & Charges", "expense", "Other", False, None)


# ---------- PATCH row lock (committed, two connections) -----------------------------------


def test_patch_waits_for_row_lock_and_rechecks_latest_state(migrated_engine, committed_user):
    uid = committed_user("account-lock")
    with Session(migrated_engine) as s:
        acc = Account(user_id=uid, name="Card", account_type=AccountType.CREDIT_CARD,
                      current_balance=Decimal("0.00"), balance_as_of=date(2026, 12, 1))  # fmt: skip
        s.add(acc)
        s.commit()
        account_id = acc.id

    outcome: dict[str, object] = {}
    pid_ready = threading.Event()

    def second_patch() -> None:
        try:
            with Session(migrated_engine) as s:
                s.execute(text("SET lock_timeout = '15s'"))
                outcome["pid"] = s.scalar(text("SELECT pg_backend_pid()"))
                pid_ready.set()
                account_svc.update_account(
                    s, uid, account_id,
                    AccountUpdate.model_validate({"currentBalance": "-500.00",
                                                  "balanceAsOf": "2026-12-02"}),
                )  # fmt: skip
                outcome["result"] = "committed"
        except AppError as exc:
            outcome["result"] = exc.code
        except BaseException as exc:
            outcome["result"] = repr(exc)
        finally:
            pid_ready.set()

    first = Session(migrated_engine)
    try:
        locked = account_svc._get_owned_for_update(first, uid, account_id)
        assert locked is not None
        locked.account_type = AccountType.SAVINGS
        first.flush()  # changed, not yet committed; the row lock is held

        worker = threading.Thread(target=second_patch)
        worker.start()
        assert pid_ready.wait(timeout=30)
        waiting = False
        deadline = time.monotonic() + 15
        with migrated_engine.connect() as watcher:
            while time.monotonic() < deadline and "result" not in outcome:
                waiting = bool(watcher.scalar(
                    text("SELECT count(*) FROM pg_locks WHERE pid = :p AND NOT granted"),
                    {"p": outcome["pid"]}))  # fmt: skip
                if waiting:
                    break
                time.sleep(0.1)
        assert waiting, f"second PATCH did not wait for the row lock: {outcome}"
        assert "result" not in outcome  # still blocked while the first holds the lock
        first.commit()
    finally:
        first.close()
    worker.join(timeout=30)
    assert outcome.get("result") == "NEGATIVE_BALANCE_NOT_ALLOWED"
    with Session(migrated_engine) as s:
        row = s.get(Account, account_id)
        assert row.account_type == AccountType.SAVINGS and row.current_balance == Decimal("0.00")


# ---------- 0003 downgrade guard and round trip (committed) --------------------------------


def _bank_txn(s, uid):
    s.add(Transaction(user_id=uid, amount=Decimal("590.00"), txn_type=TxnType.EXPENSE,
                      txn_date=date(2026, 11, 3), description="Annual card fee",
                      payment_mode=PaymentMode.DEBIT_CARD, category_id=BANK_CHARGES))  # fmt: skip


def _bank_budget(s, uid):
    s.add(Budget(user_id=uid, category_id=BANK_CHARGES, month=date(2026, 11, 1),
                 limit_amount=Decimal("500.00")))  # fmt: skip


def _bank_recurring(s, uid):
    s.add(_recurring(uid, name="Card fee", kind=RecurringKind.BILL, category_id=BANK_CHARGES))


def _balance(s, uid):
    balance = {"current_balance": Decimal("84250.00"), "balance_as_of": date(2026, 12, 1)}
    s.add(Account(user_id=uid, name="Savings", account_type=AccountType.SAVINGS, **balance))


def _threshold(s, uid):
    s.add(FinancialProfile(user_id=uid, low_balance_threshold=Decimal("5000.00")))


def _detected(s, uid):
    s.add(_recurring(uid, source=RecurringSource.DETECTED, match_key="expense|netflix"))


# (setup, position of the count that must be 1 in the guard message)
REFUSAL_CASES = {
    "transactions_using_bank_charges": (_bank_txn, 0),
    "budgets_using_bank_charges": (_bank_budget, 1),
    "recurring_using_bank_charges": (_bank_recurring, 2),
    "accounts_with_balances": (_balance, 3),
    "profiles_with_low_balance_threshold": (_threshold, 4),
    "detected_or_matched_recurring": (_detected, 5),
}
GUARD_LABELS = [
    "transactions using bank_charges", "budgets using bank_charges",
    "recurring payments using bank_charges", "accounts with balances",
    "profiles with a low-balance threshold", "detected or matched recurring payments",
]  # fmt: skip


@pytest.mark.parametrize("case", list(REFUSAL_CASES))
def test_downgrade_refuses_and_changes_nothing(migrated_engine, committed_user, case):
    setup, position = REFUSAL_CASES[case]
    uid = committed_user(f"guard-{position}")
    with Session(migrated_engine) as s:
        setup(s, uid)
        s.commit()
    before = _schema_state(migrated_engine)
    assert before["revision"] == "0005"

    with pytest.raises(DBAPIError) as exc:
        command.downgrade(_alembic_config(), "0002")
    message = str(exc.value)
    expected = ", ".join(
        f"{label}: {1 if i == position else 0}" for i, label in enumerate(GUARD_LABELS)
    )
    assert f"Refusing to downgrade 0003: it would destroy user data ({expected})" in message
    assert "No changes were made." in message
    assert _schema_state(migrated_engine) == before  # revision, schema and categories intact


def test_downgrade_to_0002_and_upgrade_back_round_trip(migrated_engine):
    cfg = _alembic_config()
    before = _schema_state(migrated_engine)
    assert before["revision"] == "0005" and _columns(before) >= M0_COLUMNS
    try:
        command.downgrade(cfg, "0002")
        down = _schema_state(migrated_engine)
        assert down["revision"] == "0002"
        assert not (M0_COLUMNS & _columns(down))
        assert len(down["categories"]) == len(before["categories"]) - 1
        assert BANK_CHARGES not in {r[0] for r in down["categories"]}
        assert not any("0003" in str(r) or "match_key" in r[0] for r in down["indexes"])
    finally:
        command.upgrade(cfg, "head")
    assert _schema_state(migrated_engine) == before  # identical schema after the round trip
