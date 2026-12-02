"""/api/v1/recurring: HTTP, validation, ownership and service rules. No database.

Data access in services/recurring.py is replaced with in-memory fakes, so these tests cover
routing, validation, the duplicate rules, confirmation and serialisation. PostgreSQL behaviour
(the unique index under concurrency, unlinking on delete) belongs to integration tests.
"""

import uuid
from datetime import date
from decimal import Decimal as D

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError

from app.api.deps import get_current_user
from app.core.errors import AppError
from app.db.session import get_db
from app.main import app
from app.models.account import Account
from app.models.enums import Frequency, RecurringKind, RecurringSource, TxnType
from app.models.recurring import RecurringPayment
from app.services import recurring as svc
from app.services import transactions as tx_svc
from tests.ledger import monthly, txn

URL = "/api/v1/recurring"
USER = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
AS_OF = date(2026, 12, 2)
NETFLIX = {
    "name": "Netflix", "kind": "subscription", "txnType": "expense", "amount": "649.00",
    "frequency": "monthly", "dayOfMonth": 20, "startDate": "2026-06-20", "merchant": "Netflix",
}  # fmt: skip
OUT_KEYS = [
    "id", "name", "kind", "txnType", "amount", "frequency", "dayOfMonth", "startDate", "endDate",
    "merchant", "categoryId", "accountId", "isActive", "source", "nextDueDate",
]  # fmt: skip


class FakeSession:
    def __init__(self, commit_error: Exception | None = None):
        self.calls: list[tuple[str, object]] = []
        self.commit_error = commit_error
        self.candidate_source = "manual"
        self.detected_payment_id = None

    def add(self, obj):
        self.calls.append(("add", obj))
        if obj.id is None:
            obj.id = uuid.uuid4()

    def scalar(self, stmt):
        if stmt.selected_columns.keys() == ["id"]:
            return self.detected_payment_id
        return self.candidate_source

    def commit(self):
        self.calls.append(("commit", None))
        if self.commit_error:
            raise self.commit_error

    def rollback(self):
        self.calls.append(("rollback", None))

    def refresh(self, obj):
        self.calls.append(("refresh", obj))

    def execute(self, stmt):
        self.calls.append(("execute", stmt))

    def delete(self, obj):
        self.calls.append(("delete", obj))

    @property
    def kinds(self):
        return [k for k, _ in self.calls]


def stored(**over) -> RecurringPayment:
    values = {
        "id": uuid.uuid4(), "user_id": USER, "name": "Netflix", "merchant": "Netflix",
        "kind": RecurringKind.SUBSCRIPTION, "txn_type": TxnType.EXPENSE,
        "amount": D("649.00"), "frequency": Frequency.MONTHLY, "day_of_month": 20,
        "start_date": date(2026, 6, 20), "end_date": None, "next_due_date": None,
        "category_id": None, "account_id": None, "is_active": True, "is_demo": False,
        "source": RecurringSource.MANUAL, "match_key": "expense:netflix",
    }  # fmt: skip
    values.update(over)
    return RecurringPayment(**values)


class _User:
    id = USER


@pytest.fixture
def env(client, monkeypatch):
    """Authenticated client; `state` holds the fake rows and ledger the service sees."""
    state = {"rows": [], "ledger": [], "session": FakeSession(), "ledger_calls": [],
             "categories": {}, "accounts": {}}  # fmt: skip

    def fetch_ledger(db, user_id, start, end):
        state["ledger_calls"].append((user_id, start, end))
        return [r for r in state["ledger"] if start <= r.txn_date <= end]

    def get_owned(db, model, obj_id, user_id):
        return next((r for r in state["rows"] if r.id == obj_id and r.user_id == user_id), None)

    monkeypatch.setattr(
        svc, "_tracked_rows", lambda db, user_id: [r for r in state["rows"] if r.user_id == user_id]
    )
    monkeypatch.setattr(svc, "fetch_ledger", fetch_ledger)
    monkeypatch.setattr(svc, "category_lookup", lambda db, user_id: {})
    monkeypatch.setattr(svc, "today_ist", lambda: AS_OF)
    # the real category/account checks run against these in-memory lookups
    monkeypatch.setattr(
        tx_svc, "get_visible_category", lambda db, cid, user_id: state["categories"].get(cid)
    )
    monkeypatch.setattr(
        tx_svc, "get_owned",
        lambda db, model, oid, user_id: state["accounts"].get(oid) if user_id == USER else None,
    )  # fmt: skip
    monkeypatch.setattr(svc, "get_financial_owned", get_owned)
    monkeypatch.setattr(svc, "_all_tracked_rows", svc._tracked_rows)
    app.dependency_overrides[get_current_user] = lambda: _User()
    app.dependency_overrides[get_db] = lambda: state["session"]
    yield client, state
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(get_db, None)


# ---------- create (manual) ------------------------------------------------------------------


def test_create_manual_monthly(env):
    client, state = env
    r = client.post(URL, json=NETFLIX)
    assert r.status_code == 201, r.text
    body = r.json()
    assert list(body) == OUT_KEYS
    assert body["amount"] == "649.00" and body["source"] == "manual"
    assert body["nextDueDate"] == "2026-12-20"
    saved = state["session"].calls[0][1]
    assert saved.match_key == "expense:netflix" and saved.is_demo is False
    assert saved.user_id == USER and saved.txn_type == TxnType.EXPENSE
    assert state["session"].kinds == ["add", "commit", "refresh"]


@pytest.mark.parametrize(
    "frequency,start,day,expected_day,next_due",
    [
        ("quarterly", "2026-01-15", None, 15, "2027-01-15"),
        ("yearly", "2026-03-31", None, 31, "2027-03-31"),
        ("weekly", "2026-11-02", None, None, "2026-12-07"),
    ],
)
def test_create_other_frequencies(env, frequency, start, day, expected_day, next_due):
    client, _ = env
    body = {**NETFLIX, "frequency": frequency, "startDate": start, "dayOfMonth": day}
    r = client.post(URL, json=body)
    assert r.status_code == 201, r.text
    assert r.json()["dayOfMonth"] == expected_day and r.json()["nextDueDate"] == next_due


@pytest.mark.parametrize(
    "patch,code",
    [
        ({"frequency": "weekly", "dayOfMonth": 3}, "INVALID_SCHEDULE"),
        ({"endDate": "2026-06-19"}, "INVALID_SCHEDULE"),
        ({"txnType": "transfer"}, "VALIDATION_ERROR"),
        ({"amount": 649.5}, "VALIDATION_ERROR"),
        ({"amount": "0.00"}, "VALIDATION_ERROR"),
        ({"dayOfMonth": 32}, "VALIDATION_ERROR"),
        ({"dayOfMonth": "5"}, "VALIDATION_ERROR"),
        ({"startDate": "1999-12-31"}, "VALIDATION_ERROR"),
        ({"name": "  "}, "VALIDATION_ERROR"),
        ({"source": "detected"}, "VALIDATION_ERROR"),
        ({"matchKey": "x"}, "VALIDATION_ERROR"),
        ({"isDemo": True}, "VALIDATION_ERROR"),
    ],
)
def test_create_validation(env, patch, code):
    client, state = env
    r = client.post(URL, json={**NETFLIX, **patch})
    assert r.status_code == 422 and r.json()["error"]["code"] == code
    assert "commit" not in state["session"].kinds


def test_duplicate_same_merchant_similar_amount_is_409(env):
    client, state = env
    existing = stored()
    state["rows"].append(existing)
    r = client.post(URL, json={**NETFLIX, "amount": "699.00"})  # within 15%
    assert r.status_code == 409
    assert r.json()["error"] == {
        "code": "RECURRING_ALREADY_TRACKED",
        "message": "This recurring payment is already tracked",
        "details": {"recurringPaymentId": str(existing.id)},
    }
    assert state["session"].calls == []


def test_separate_subscription_same_merchant_gets_its_own_key(env):
    client, state = env
    state["rows"].append(stored())
    r = client.post(URL, json={**NETFLIX, "amount": "199.00", "dayOfMonth": 5})
    assert r.status_code == 201
    assert state["session"].calls[0][1].match_key == "expense:netflix:d05"


def test_no_merchant_means_no_key_and_no_duplicate_check(env):
    client, state = env
    state["rows"].append(stored())
    body = {k: v for k, v in NETFLIX.items() if k != "merchant"}
    assert client.post(URL, json=body).status_code == 201
    assert state["session"].calls[0][1].match_key is None


def test_concurrent_duplicate_is_409_and_rolled_back(env):
    client, state = env
    error = IntegrityError("INSERT", {}, Exception("uq_recurring_payments_user_match_key"))
    state["session"] = FakeSession(commit_error=error)
    app.dependency_overrides[get_db] = lambda: state["session"]
    r = client.post(URL, json=NETFLIX)
    assert r.status_code == 409 and r.json()["error"]["code"] == "RECURRING_ALREADY_TRACKED"
    assert state["session"].kinds == ["add", "commit", "rollback"]


# ---------- list, update, delete -------------------------------------------------------------


def test_list_with_amount_change_alert(env):
    client, state = env
    p = stored()
    state["rows"].append(p)
    state["ledger"] = [txn(date(2026, 11, 20), "799.00", "Netflix")]
    r = client.get(URL)
    assert r.status_code == 200
    body = r.json()
    assert [i["id"] for i in body["items"]] == [str(p.id)]
    [alert] = body["alerts"]
    assert alert["code"] == "RECURRING_AMOUNT_CHANGED" and alert["severity"] == "warning"
    assert alert["message"] == (
        "Netflix: the last payment on 20 Nov 2026 was ₹799.00, ₹150.00 more than the "
        "₹649.00 you track."
    )
    assert alert["details"]["change"] == "150.00" and alert["details"]["changeRatio"] == 0.2311
    assert state["ledger_calls"][0] == (USER, date(2026, 7, 28), AS_OF)


def test_list_empty_does_not_load_transactions(env):
    client, state = env
    assert client.get(URL).json() == {"items": [], "alerts": []}
    assert state["ledger_calls"] == []


def test_patch_changes_only_sent_fields(env):
    client, state = env
    p = stored()
    state["rows"].append(p)
    r = client.patch(f"{URL}/{p.id}", json={"amount": "799.00"})
    assert r.status_code == 200, r.text
    assert r.json()["amount"] == "799.00" and r.json()["name"] == "Netflix"
    assert p.match_key == "expense:netflix"  # still its own key


def test_patch_switch_to_weekly_drops_day_of_month(env):
    client, state = env
    p = stored()
    state["rows"].append(p)
    r = client.patch(f"{URL}/{p.id}", json={"frequency": "weekly"})
    assert r.status_code == 200 and r.json()["dayOfMonth"] is None


@pytest.mark.parametrize("field", ["name", "kind", "txnType", "amount", "frequency", "isActive"])
def test_patch_rejects_null_required_fields(env, field):
    client, state = env
    p = stored()
    state["rows"].append(p)
    r = client.patch(f"{URL}/{p.id}", json={field: None})
    assert r.status_code == 422


def test_patch_and_delete_other_users_payment_is_404(env):
    client, state = env
    theirs = stored(user_id=uuid.uuid4())
    state["rows"].append(theirs)
    for r in (
        client.patch(f"{URL}/{theirs.id}", json={"name": "x"}),
        client.delete(f"{URL}/{theirs.id}"),
    ):
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "RECURRING_NOT_FOUND"
    assert state["session"].calls == []


def test_delete_unlinks_transactions_then_deletes(env):
    client, state = env
    p = stored()
    state["rows"].append(p)
    r = client.delete(f"{URL}/{p.id}")
    assert r.status_code == 204 and r.content == b""
    assert state["session"].kinds == ["execute", "delete", "commit"]
    stmt = state["session"].calls[0][1]
    sql = str(stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))
    assert sql.startswith("UPDATE transactions SET recurring_payment_id=NULL")
    assert f"transactions.user_id = '{USER}'" in sql.replace("::UUID", "")


# ---------- candidates -----------------------------------------------------------------------


def _netflix_history():
    return monthly("Netflix", ["649.00"] * 5 + ["799.00"], date(2026, 6, 1), 20)


def test_candidates_listed_with_contract_fields(env):
    client, state = env
    state["ledger"] = _netflix_history()
    r = client.get(f"{URL}/candidates")
    assert r.status_code == 200
    body = r.json()
    assert body["asOf"] == "2026-12-02" and body["algorithmVersion"] == "recurring-1.1"
    [c] = body["items"]
    assert c["matchKey"] == "expense:netflix" and c["frequency"] == "monthly"
    assert (c["typicalAmount"], c["latestAmount"]) == ("649.00", "799.00")
    assert c["amountChange"] == {
        "previousAmount": "649.00", "latestAmount": "799.00", "change": "150.00",
        "changeRatio": 0.2311, "isSignificant": True,
    }  # fmt: skip
    assert c["confidence"] == 0.95 and c["occurrences"] == 6 and c["nextDueDate"] == "2026-12-20"
    assert state["ledger_calls"][0] == (USER, date(2025, 12, 2), AS_OF)


def test_confirm_tracks_candidate_and_it_disappears(env):
    client, state = env
    state["ledger"] = _netflix_history()
    r = client.post(f"{URL}/candidates/confirm", json={"matchKey": "expense:netflix"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["source"] == "detected" and body["amount"] == "799.00"
    assert body["frequency"] == "monthly" and body["dayOfMonth"] == 20
    assert body["startDate"] == "2026-06-20" and body["kind"] == "bill"
    saved = state["session"].calls[0][1]
    assert saved.match_key == "expense:netflix" and saved.is_demo is False
    state["rows"].append(saved)
    assert client.get(f"{URL}/candidates").json()["items"] == []
    again = client.post(f"{URL}/candidates/confirm", json={"matchKey": "expense:netflix"})
    assert again.status_code == 404


def test_confirm_with_custom_name_and_kind(env):
    client, state = env
    state["ledger"] = _netflix_history()
    body = {"matchKey": "expense:netflix", "name": "Netflix Premium", "kind": "subscription"}
    r = client.post(f"{URL}/candidates/confirm", json=body)
    assert r.json()["name"] == "Netflix Premium" and r.json()["kind"] == "subscription"


def test_confirm_demo_candidate_keeps_demo_marker(env):
    client, state = env
    state["ledger"] = _netflix_history()
    state["session"].candidate_source = "demo"
    response = client.post(f"{URL}/candidates/confirm", json={"matchKey": "expense:netflix"})
    assert response.status_code == 201
    assert state["session"].calls[0][1].is_demo is True


def test_confirm_unknown_candidate_is_404(env):
    client, _ = env
    r = client.post(f"{URL}/candidates/confirm", json={"matchKey": "expense:nobody"})
    assert r.status_code == 404
    assert r.json()["error"]["details"] == {"matchKey": "expense:nobody"}


def test_confirm_rejects_extra_fields(env):
    client, _ = env
    r = client.post(f"{URL}/candidates/confirm", json={"matchKey": "k", "amount": "1.00"})
    assert r.status_code == 422


# ---------- upcoming -------------------------------------------------------------------------


def test_upcoming_statuses_and_total(env):
    client, state = env
    rent = stored(name="Rent", merchant="Prestige", kind=RecurringKind.RENT,
                  amount=D("28000.00"), day_of_month=1, start_date=date(2026, 1, 1),
                  match_key="expense:prestige")  # fmt: skip
    netflix = stored(day_of_month=28, start_date=date(2026, 1, 28))
    state["rows"] += [rent, netflix]
    state["ledger"] = [txn(date(2026, 12, 1), "28000.00", "Prestige")]
    r = client.get(f"{URL}/upcoming?days=30")
    assert r.status_code == 200
    body = r.json()
    got = [(b["name"], b["dueDate"], b["status"]) for b in body["items"]]
    assert got == [
        ("Netflix", "2026-11-28", "overdue"),
        ("Rent", "2026-12-01", "paid"),
        ("Netflix", "2026-12-28", "scheduled"),
        ("Rent", "2027-01-01", "scheduled"),
    ]
    assert body["items"][1]["id"] == f"{rent.id}:2026-12-01"
    assert body["totalDue"] == "29298.00"  # 649 + 649 + 28000 (paid rent excluded)


@pytest.mark.parametrize("days", ["6", "61", "x"])
def test_upcoming_days_range(env, days):
    client, _ = env
    assert client.get(f"{URL}/upcoming?days={days}").status_code == 422


def test_unknown_query_parameter(env):
    client, _ = env
    r = client.get(f"{URL}?month=2026-12")
    assert r.status_code == 422 and r.json()["error"]["code"] == "UNKNOWN_QUERY_PARAMETER"


# ---------- auth and OpenAPI -----------------------------------------------------------------


@pytest.mark.parametrize(
    "method,path",
    [("get", ""), ("post", ""), ("get", "/candidates"), ("post", "/candidates/confirm"),
     ("get", "/upcoming"), ("patch", f"/{uuid.uuid4()}"), ("delete", f"/{uuid.uuid4()}")],
)  # fmt: skip
def test_requires_authentication(client, method, path):
    app.dependency_overrides[get_db] = lambda: None
    try:
        kwargs = {"json": {}} if method in ("post", "patch") else {}
        r = getattr(client, method)(f"{URL}{path}", **kwargs)
    finally:
        app.dependency_overrides.pop(get_db, None)
    assert r.status_code == 401 and r.json()["error"]["code"] == "NOT_AUTHENTICATED"


def test_openapi_documents_recurring(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert set(paths[URL]) == {"get", "post"}
    assert set(paths[f"{URL}/{{recurring_id}}"]) == {"patch", "delete"}
    assert "get" in paths[f"{URL}/candidates"] and "get" in paths[f"{URL}/upcoming"]
    assert "post" in paths[f"{URL}/candidates/confirm"]
    for ops in (paths[URL], paths[f"{URL}/candidates"], paths[f"{URL}/upcoming"]):
        assert all(op.get("security") for op in ops.values())


def test_service_rules_directly():
    with pytest.raises(AppError) as exc:
        svc._check_schedule(Frequency.WEEKLY, 5, date(2026, 1, 1), None)
    assert exc.value.code == "INVALID_SCHEDULE"
    assert svc._check_schedule(Frequency.MONTHLY, None, date(2026, 1, 31), None) == 31


def test_ledger_and_tracked_queries_are_user_scoped():
    from app.services.analytics import ledger_query

    sql = str(
        ledger_query(USER, date(2026, 1, 1), AS_OF).compile(
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
    ).replace("::UUID", "")
    assert f"transactions.user_id = '{USER}'" in sql
    assert "transactions.recurring_payment_id" in sql and "ORDER BY transactions.txn_date" in sql

    class Capture:
        def scalars(self, stmt):
            self.stmt = stmt
            return []

    db = Capture()
    svc._tracked_rows(db, USER)
    tracked_sql = str(
        db.stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})
    ).replace("::UUID", "")
    assert f"recurring_payments.user_id = '{USER}'" in tracked_sql


# ---------- category and account checks (real validation paths) -----------------------------


def _category(kind=TxnType.EXPENSE):
    from types import SimpleNamespace

    return SimpleNamespace(kind=kind, name="Subscriptions")


def test_create_with_valid_category_and_account(env):
    client, state = env
    cat, acc = uuid.uuid4(), uuid.uuid4()
    state["categories"][cat] = _category()
    state["accounts"][acc] = Account(is_demo=False)
    r = client.post(URL, json={**NETFLIX, "categoryId": str(cat), "accountId": str(acc)})
    assert r.status_code == 201, r.text
    assert (r.json()["categoryId"], r.json()["accountId"]) == (str(cat), str(acc))


@pytest.mark.parametrize(
    "field,which,status,code",
    [
        ("categoryId", "unknown", 404, "CATEGORY_NOT_FOUND"),
        ("categoryId", "income", 422, "CATEGORY_TYPE_MISMATCH"),
        ("accountId", "unknown", 404, "ACCOUNT_NOT_FOUND"),
    ],
)
def test_create_rejects_bad_category_or_account(env, field, which, status, code):
    client, state = env
    income = uuid.uuid4()
    state["categories"][income] = _category(TxnType.INCOME)
    value = str(income) if which == "income" else str(uuid.uuid4())
    r = client.post(URL, json={**NETFLIX, field: value})
    assert (r.status_code, r.json()["error"]["code"]) == (status, code)
    assert "commit" not in state["session"].kinds


def test_patch_category_type_mismatch(env):
    client, state = env
    p = stored()
    state["rows"].append(p)
    income = uuid.uuid4()
    state["categories"][income] = _category(TxnType.INCOME)
    r = client.patch(f"{URL}/{p.id}", json={"categoryId": str(income)})
    assert r.status_code == 422 and r.json()["error"]["code"] == "CATEGORY_TYPE_MISMATCH"


# ---------- duplicate rule and keys (I3) ------------------------------------------------------

SIP = {
    "name": "Index fund SIP", "kind": "sip", "txnType": "investment", "amount": "5000.00",
    "frequency": "monthly", "dayOfMonth": 5, "startDate": "2026-01-05",
    "merchant": "Zerodha Coin",
}  # fmt: skip


def _sip_row(**over):
    values = {
        "name": "SIP", "merchant": "Zerodha Coin", "kind": RecurringKind.SIP,
        "txn_type": TxnType.INVESTMENT, "amount": D("5000.00"), "day_of_month": 5,
        "start_date": date(2026, 1, 5), "match_key": "investment:zerodha coin",
    }  # fmt: skip
    values.update(over)
    return stored(**values)


def test_two_sips_same_merchant_and_amount_on_different_days_are_allowed(env):
    client, state = env
    state["rows"].append(_sip_row())
    r = client.post(URL, json={**SIP, "dayOfMonth": 10, "startDate": "2026-01-10"})
    assert r.status_code == 201, r.text
    assert state["session"].calls[0][1].match_key == "investment:zerodha coin:d10"


def test_same_day_same_amount_different_accounts_are_allowed(env):
    client, state = env
    a1, a2 = uuid.uuid4(), uuid.uuid4()
    state["accounts"][a2] = Account(is_demo=False)
    state["rows"].append(_sip_row(account_id=a1))
    r = client.post(URL, json={**SIP, "accountId": str(a2)})
    assert r.status_code == 201
    assert state["session"].calls[0][1].match_key == "investment:zerodha coin:d05"


@pytest.mark.parametrize("change", [{}, {"dayOfMonth": 7}, {"amount": "5400.00"}])
def test_same_payment_is_409(env, change):
    client, state = env
    existing = _sip_row()
    state["rows"].append(existing)
    r = client.post(URL, json={**SIP, **change})
    assert r.status_code == 409
    assert r.json()["error"]["details"] == {"recurringPaymentId": str(existing.id)}


def test_weekly_and_monthly_at_same_merchant_and_amount_are_separate(env):
    client, state = env
    state["rows"].append(_sip_row())
    body = {**SIP, "frequency": "weekly", "dayOfMonth": None, "startDate": "2026-11-02"}
    r = client.post(URL, json=body)
    assert r.status_code == 201
    assert state["session"].calls[0][1].match_key == "investment:zerodha coin:mon"


def test_key_collisions_get_a_numbered_suffix(env):
    client, state = env
    keys = (
        "investment:zerodha coin",
        "investment:zerodha coin:d05",
        "investment:zerodha coin:d05:5000.00",
    )
    for key in keys:
        state["rows"].append(_sip_row(match_key=key, account_id=uuid.uuid4()))
    acc = uuid.uuid4()
    state["accounts"][acc] = Account(is_demo=False)
    r = client.post(URL, json={**SIP, "accountId": str(acc)})
    assert r.status_code == 201
    assert state["session"].calls[0][1].match_key == "investment:zerodha coin:d05:2"


def test_patch_into_a_duplicate_is_409(env):
    client, state = env
    first = _sip_row()
    second = _sip_row(
        day_of_month=20, start_date=date(2026, 1, 20), match_key="investment:zerodha coin:d20"
    )
    state["rows"] += [first, second]
    r = client.patch(f"{URL}/{second.id}", json={"dayOfMonth": 6})
    assert r.status_code == 409
    assert r.json()["error"]["details"]["recurringPaymentId"] == str(first.id)
    assert second.day_of_month == 20  # unchanged


def test_patch_keeps_its_key_when_the_price_changes(env):
    client, state = env
    p = _sip_row(match_key="investment:zerodha coin:d05")
    state["rows"].append(p)
    assert client.patch(f"{URL}/{p.id}", json={"amount": "6000.00"}).status_code == 200
    assert p.match_key == "investment:zerodha coin:d05"


def test_reactivating_a_duplicate_is_409_otherwise_allowed(env):
    client, state = env
    active = _sip_row()
    paused = _sip_row(is_active=False, match_key="investment:zerodha coin:d05")
    state["rows"] += [active, paused]
    r = client.patch(f"{URL}/{paused.id}", json={"isActive": True})
    assert r.status_code == 409 and paused.is_active is False
    state["rows"].remove(active)
    assert client.patch(f"{URL}/{paused.id}", json={"isActive": True}).status_code == 200


def test_other_integrity_error_is_data_conflict(env):
    client, state = env
    error = IntegrityError("INSERT", {}, Exception("fk_recurring_payments_category_id"))
    state["session"] = FakeSession(commit_error=error)
    app.dependency_overrides[get_db] = lambda: state["session"]
    r = client.post(URL, json=NETFLIX)
    assert r.status_code == 409
    assert r.json()["error"] == {
        "code": "DATA_CONFLICT",
        "message": "The data changed while saving; reload and try again",
        "details": None,
    }
    assert state["session"].kinds == ["add", "commit", "rollback"]


# ---------- confirm edge cases --------------------------------------------------------------


def test_confirm_race_with_another_request_is_409(env):
    client, state = env
    state["ledger"] = _netflix_history()
    error = IntegrityError("INSERT", {}, Exception("uq_recurring_payments_user_match_key"))
    state["session"] = FakeSession(commit_error=error)
    app.dependency_overrides[get_db] = lambda: state["session"]
    r = client.post(f"{URL}/candidates/confirm", json={"matchKey": "expense:netflix"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "RECURRING_ALREADY_TRACKED"


def test_confirm_weekly_candidate(env):
    from tests.ledger import weekly

    client, state = env
    state["ledger"] = weekly("Ramesh Driver", ["1500.00"] * 8, date(2026, 10, 12))
    r = client.post(f"{URL}/candidates/confirm", json={"matchKey": "expense:ramesh driver"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert (body["frequency"], body["dayOfMonth"]) == ("weekly", None)
    assert (body["startDate"], body["nextDueDate"]) == ("2026-11-30", "2026-12-07")


def test_confirm_next_to_a_tracked_plan_on_another_day(env):
    client, state = env
    state["rows"].append(stored(amount=D("199.00"), day_of_month=5, start_date=date(2026, 1, 5)))
    state["ledger"] = _netflix_history()  # the Rs 649 plan on the 20th
    r = client.post(f"{URL}/candidates/confirm", json={"matchKey": "expense:netflix"})
    assert r.status_code == 201
    assert state["session"].calls[0][1].match_key == "expense:netflix:d20"


# ---------- alerts and bills through the API -------------------------------------------------


def test_food_order_at_subscription_merchant_raises_no_alert(env):
    client, state = env
    sub = stored(name="Swiggy One", merchant="Swiggy", amount=D("299.00"), day_of_month=10,
                 start_date=date(2026, 1, 10))  # fmt: skip
    state["rows"].append(sub)
    state["ledger"] = [
        txn(date(2026, 11, 10), "299.00", "Swiggy"),
        txn(date(2026, 11, 29), "486.50", "Swiggy"),
    ]
    assert client.get(URL).json()["alerts"] == []


def test_upcoming_keeps_an_old_unpaid_bill_overdue(env):
    client, state = env
    rent = stored(name="Rent", merchant="Landlord", amount=D("28000.00"), day_of_month=10,
                  start_date=date(2026, 1, 10))  # fmt: skip
    state["rows"].append(rent)
    body = client.get(f"{URL}/upcoming").json()
    assert [(b["dueDate"], b["status"]) for b in body["items"]] == [
        ("2026-11-10", "overdue"),
        ("2026-12-10", "scheduled"),
    ]
    assert state["ledger_calls"][0] == (USER, date(2026, 11, 5), AS_OF)


@pytest.mark.parametrize("days", ["7", "60"])
def test_upcoming_days_limits_accepted(env, days):
    client, _ = env
    r = client.get(f"{URL}/upcoming?days={days}")
    assert r.status_code == 200 and r.json()["days"] == int(days)
