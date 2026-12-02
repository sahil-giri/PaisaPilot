"""POST / PATCH /api/v1/accounts and the GET /accounts additions (M0 contract v0.2). No database.

The session is an in-memory fake, so these tests prove validation, the service rules, the SQL
that is built (including the PATCH row lock) and the endpoint wiring. That two real
connections actually serialise on the lock is an integration test on the test branch.
"""

import uuid
from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

import app.schemas.account as account_schema
from app.api.deps import get_current_user
from app.core.errors import AppError
from app.db.session import get_db
from app.main import app
from app.models.account import Account
from app.models.enums import AccountType
from app.schemas.account import AccountCreate, AccountUpdate
from app.services import accounts as svc

URL = "/api/v1/accounts"
USER_A = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
USER_B = uuid.UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")
TODAY = date(2026, 12, 2)
BASE = {"name": "HDFC Savings", "accountType": "savings"}
NEG = {"currentBalance": "-12000.00", "balanceAsOf": "2026-12-01"}
ACCOUNT_KEYS = [
    "id", "name", "accountType", "institution", "last4", "isActive", "currentBalance",
    "balanceAsOf",
]  # fmt: skip
NEGATIVE_ALLOWED = {AccountType.CREDIT_CARD, AccountType.LOAN}


@pytest.fixture(autouse=True)
def pinned_today(monkeypatch):
    """balanceAsOf is validated against India's date; pin it so tests don't depend on the clock."""
    monkeypatch.setattr(account_schema, "today_ist", lambda: TODAY)


def compiled(stmt) -> str:
    sql = stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})
    return " ".join(str(sql).split()).replace("::UUID", "")


class FakeSession:
    """Records calls; `scalar` returns `existing` (None = not found for this user)."""

    def __init__(self, existing=None):
        self.existing, self.calls = existing, []

    def scalar(self, stmt):
        self.calls.append(("scalar", stmt))
        return self.existing

    def scalars(self, stmt):
        self.calls.append(("scalars", stmt))
        return iter([] if self.existing is None else [self.existing])

    def add(self, obj):
        self.calls.append(("add", obj))
        if obj.id is None:
            obj.id = uuid.uuid4()

    def commit(self):
        self.calls.append(("commit", None))

    def refresh(self, obj):
        self.calls.append(("refresh", obj))

    @property
    def kinds(self):
        return [k for k, _ in self.calls]


class _FakeUser:
    id = USER_A


def stored(account_type=AccountType.SAVINGS, balance=None, as_of=None, is_demo=False):
    return Account(
        id=uuid.uuid4(), user_id=USER_A, name="Old name", account_type=account_type,
        institution="HDFC Bank", last4="1234", is_active=True, current_balance=balance,
        balance_as_of=as_of, is_demo=is_demo,
    )  # fmt: skip


def update(session, account, body):
    return svc.update_account(session, USER_A, account.id, AccountUpdate.model_validate(body))


@pytest.fixture
def serve(client):
    def _serve(session):
        app.dependency_overrides[get_db] = lambda: session
        return session

    app.dependency_overrides[get_current_user] = lambda: _FakeUser()
    yield client, _serve
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(get_db, None)


# ---------- balance pair rule ---------------------------------------------------------------

PAIR_ACCEPTED = [
    {},
    {"currentBalance": "45000.00", "balanceAsOf": "2026-12-01"},
    {"currentBalance": None, "balanceAsOf": None},
]
PAIR_REJECTED = [
    {"currentBalance": "1.00"},
    {"balanceAsOf": "2026-12-01"},
    {"currentBalance": None},
    {"balanceAsOf": None},
    {"currentBalance": "1.00", "balanceAsOf": None},
    {"currentBalance": None, "balanceAsOf": "2026-12-01"},
]


@pytest.mark.parametrize("model,base", [(AccountCreate, BASE), (AccountUpdate, {})])
@pytest.mark.parametrize("pair", PAIR_ACCEPTED)
def test_balance_pair_accepted(model, base, pair):
    model.model_validate({**base, **pair})


@pytest.mark.parametrize("model,base", [(AccountCreate, BASE), (AccountUpdate, {})])
@pytest.mark.parametrize("pair", PAIR_REJECTED)
def test_balance_pair_rejected(model, base, pair):
    with pytest.raises(ValidationError, match="currentBalance and balanceAsOf must be provided"):
        model.model_validate({**base, **pair})


# ---------- field validation ----------------------------------------------------------------


@pytest.mark.parametrize("as_of", ["2026-12-02", "2000-01-01"])
def test_balance_date_boundaries_accepted(as_of):
    AccountCreate.model_validate({**BASE, "currentBalance": "1.00", "balanceAsOf": as_of})


@pytest.mark.parametrize(
    "as_of,message",
    [("2026-12-03", "cannot be in the future"), ("1999-12-31", "on or after 2000-01-01")],
)
def test_balance_date_out_of_range_rejected(as_of, message):
    with pytest.raises(ValidationError, match=message):
        AccountCreate.model_validate({**BASE, "currentBalance": "1.00", "balanceAsOf": as_of})


@pytest.mark.parametrize(
    "body",
    [
        {"accountType": "savings"}, {**BASE, "name": "   "}, {**BASE, "name": "a" * 81},
        {"name": "x"}, {**BASE, "accountType": "fixed_deposit"}, {**BASE, "accountType": None},
        {**BASE, "last4": "123"}, {**BASE, "last4": "12ab"}, {**BASE, "last4": "4111111111111111"},
        {**BASE, "last4": 1234}, {**BASE, "institution": "b" * 81}, {**BASE, "isActive": "yes"},
        {**BASE, "isActive": 1}, {**BASE, "currentBalance": 10.5, "balanceAsOf": "2026-12-01"},
        {**BASE, "currentBalance": "1.005", "balanceAsOf": "2026-12-01"},
        {**BASE, "isDemo": True}, {**BASE, "userId": str(USER_B)}, {**BASE, "id": str(USER_B)},
        {**BASE, "account_type": "savings"},
    ],
)  # fmt: skip
def test_create_rejects_invalid_body(body):
    with pytest.raises(ValidationError):
        AccountCreate.model_validate(body)


def test_create_normalises_text_and_defaults():
    c = AccountCreate.model_validate({**BASE, "name": "  HDFC  ", "institution": "   "})
    assert c.name == "HDFC" and c.institution is None and c.last4 is None
    assert c.is_active is True and c.current_balance is None and c.balance_as_of is None


def test_name_length_boundaries():
    AccountCreate.model_validate({**BASE, "name": "a"})
    AccountCreate.model_validate({**BASE, "name": "a" * 80})


@pytest.mark.parametrize("field", ["name", "accountType", "isActive"])
def test_update_rejects_null_for_required_fields(field):
    with pytest.raises(ValidationError, match=f"{field} cannot be null"):
        AccountUpdate.model_validate({field: None})


def test_update_allows_clearing_optional_text():
    u = AccountUpdate.model_validate({"institution": None, "last4": None})
    assert u.model_fields_set == {"institution", "last4"}


@pytest.mark.parametrize("key", ["isDemo", "id", "userId", "is_active"])
def test_update_rejects_non_updatable_keys(key):
    with pytest.raises(ValidationError):
        AccountUpdate.model_validate({key: True})


# ---------- service: create ------------------------------------------------------------------


@pytest.mark.parametrize("account_type", list(AccountType))
def test_negative_balance_on_create_only_for_credit_card_and_loan(account_type):
    session = FakeSession()
    body = AccountCreate.model_validate({"name": "X", "accountType": account_type.value, **NEG})
    if account_type in NEGATIVE_ALLOWED:
        account = svc.create_account(session, USER_A, body)
        assert account.current_balance == Decimal("-12000.00")
        assert session.kinds == ["add", "commit", "refresh"]
    else:
        with pytest.raises(AppError) as exc:
            svc.create_account(session, USER_A, body)
        assert exc.value.status_code == 422
        assert exc.value.code == "NEGATIVE_BALANCE_NOT_ALLOWED"
        assert exc.value.details == {
            "accountType": account_type.value,
            "currentBalance": "-12000.00",
        }
        assert session.calls == []


def test_zero_balance_allowed_on_any_account():
    body = AccountCreate.model_validate(
        {**BASE, "currentBalance": "0.00", "balanceAsOf": "2026-12-01"}
    )
    assert svc.create_account(FakeSession(), USER_A, body).current_balance == Decimal("0.00")


def test_create_is_real_data_owned_by_the_caller():
    account = svc.create_account(FakeSession(), USER_A, AccountCreate.model_validate(BASE))
    assert account.is_demo is False
    assert account.user_id == USER_A


def test_create_takes_no_lock_and_reads_nothing():
    session = FakeSession()
    svc.create_account(session, USER_A, AccountCreate.model_validate(BASE))
    assert session.kinds == ["add", "commit", "refresh"]


# ---------- service: update (merged state, ownership, lock) ----------------------------------


def test_lookup_is_scoped_locked_and_refreshes_cached_rows():
    session = FakeSession(existing=None)
    with pytest.raises(AppError):
        svc.update_account(session, USER_A, uuid.uuid4(), AccountUpdate.model_validate({}))
    stmt = session.calls[0][1]
    sql = compiled(stmt)
    assert f"accounts.user_id = '{USER_A}'" in sql
    assert "accounts.id = " in sql
    assert sql.endswith("FOR UPDATE")
    assert not any(w in sql for w in ("NOWAIT", "SKIP LOCKED", "FOR SHARE", "FOR NO KEY"))
    assert stmt.get_execution_options().get("populate_existing") is True


def test_missing_or_other_users_account_is_404():
    session = FakeSession(existing=None)
    with pytest.raises(AppError) as exc:
        svc.update_account(
            session, USER_A, uuid.uuid4(), AccountUpdate.model_validate({"name": "x"})
        )
    assert (exc.value.status_code, exc.value.code, exc.value.message) == (
        404,
        "ACCOUNT_NOT_FOUND",
        "Account not found",
    )
    assert session.kinds == ["scalar"]


def test_type_change_checked_against_stored_negative_balance():
    account = stored(AccountType.CREDIT_CARD, Decimal("-5000.00"), date(2026, 11, 30))
    session = FakeSession(existing=account)
    with pytest.raises(AppError) as exc:
        update(session, account, {"accountType": "savings"})
    assert exc.value.code == "NEGATIVE_BALANCE_NOT_ALLOWED"
    assert account.account_type == AccountType.CREDIT_CARD  # nothing applied
    assert session.kinds == ["scalar"]  # no commit


def test_negative_balance_on_savings_rejected_and_unchanged():
    account = stored(AccountType.SAVINGS, Decimal("100.00"), date(2026, 11, 30))
    session = FakeSession(existing=account)
    with pytest.raises(AppError):
        update(session, account, NEG)
    assert account.current_balance == Decimal("100.00")
    assert account.balance_as_of == date(2026, 11, 30)
    assert "commit" not in session.kinds


def test_type_change_to_loan_with_negative_balance_allowed():
    account = stored(AccountType.SAVINGS, Decimal("100.00"), date(2026, 11, 30))
    update(FakeSession(existing=account), account, {"accountType": "loan", **NEG})
    assert account.account_type == AccountType.LOAN
    assert account.current_balance == Decimal("-12000.00")


def test_type_change_while_clearing_balance_allowed():
    account = stored(AccountType.CREDIT_CARD, Decimal("-5000.00"), date(2026, 11, 30))
    body = {"accountType": "savings", "currentBalance": None, "balanceAsOf": None}
    update(FakeSession(existing=account), account, body)
    assert account.account_type == AccountType.SAVINGS
    assert account.current_balance is None and account.balance_as_of is None


def test_negative_balance_on_existing_credit_card_allowed():
    account = stored(AccountType.CREDIT_CARD, Decimal("-5000.00"), date(2026, 11, 30))
    update(FakeSession(existing=account), account, NEG)
    assert account.current_balance == Decimal("-12000.00")
    assert account.balance_as_of == date(2026, 12, 1)


def test_rule_uses_the_row_returned_by_the_locked_read():
    """A concurrent PATCH committed savings before this request's lock was granted."""
    account = stored(AccountType.CREDIT_CARD, Decimal("-100.00"), date(2026, 11, 30))

    class RacingSession(FakeSession):
        def scalar(self, stmt):
            self.calls.append(("scalar", stmt))
            self.existing.account_type = AccountType.SAVINGS
            return self.existing

    session = RacingSession(existing=account)
    with pytest.raises(AppError) as exc:
        update(session, account, NEG)
    assert exc.value.code == "NEGATIVE_BALANCE_NOT_ALLOWED"
    assert account.current_balance == Decimal("-100.00")
    assert "commit" not in session.kinds


def test_rename_leaves_every_other_field_unchanged():
    account = stored(AccountType.SAVINGS, Decimal("45000.00"), date(2026, 11, 30), is_demo=True)
    session = FakeSession(existing=account)
    update(session, account, {"name": "Renamed"})
    assert account.name == "Renamed"
    assert (account.account_type, account.institution, account.last4, account.is_active) == (
        AccountType.SAVINGS,
        "HDFC Bank",
        "1234",
        True,
    )
    assert account.current_balance == Decimal("45000.00")
    assert account.balance_as_of == date(2026, 11, 30)
    assert account.is_demo is True  # is_demo is preserved on update
    assert account.user_id == USER_A
    assert session.kinds == ["scalar", "commit", "refresh"]


def test_clearing_institution_and_last4():
    account = stored()
    update(FakeSession(existing=account), account, {"institution": None, "last4": None})
    assert account.institution is None and account.last4 is None
    assert account.name == "Old name"


# ---------- HTTP -----------------------------------------------------------------------------


def test_post_returns_201_with_contract_shape(serve):
    client, use = serve
    use(FakeSession())
    body = {
        **BASE, "institution": "HDFC Bank", "last4": "4321", "currentBalance": "45000.00",
        "balanceAsOf": "2026-12-01",
    }  # fmt: skip
    r = client.post(URL, json=body)
    assert r.status_code == 201, r.text
    j = r.json()
    assert list(j) == ACCOUNT_KEYS
    assert j["name"] == "HDFC Savings" and j["accountType"] == "savings"
    assert j["currentBalance"] == "45000.00" and j["balanceAsOf"] == "2026-12-01"
    assert j["isActive"] is True and j["last4"] == "4321"
    assert "isDemo" not in j and "userId" not in j


def test_post_without_balance_returns_nulls(serve):
    client, use = serve
    use(FakeSession())
    r = client.post(URL, json={"name": "Cash", "accountType": "cash"})
    assert r.status_code == 201
    assert r.json()["currentBalance"] is None and r.json()["balanceAsOf"] is None


def test_post_negative_wallet_uses_error_envelope(serve):
    client, use = serve
    use(FakeSession())
    r = client.post(URL, json={"name": "Paytm", "accountType": "wallet", **NEG})
    assert r.status_code == 422
    assert r.json() == {
        "error": {
            "code": "NEGATIVE_BALANCE_NOT_ALLOWED",
            "message": "Only credit_card and loan accounts can have a negative balance",
            "details": {"accountType": "wallet", "currentBalance": "-12000.00"},
        }
    }


def test_post_pair_violation_is_validation_error(serve):
    client, use = serve
    session = use(FakeSession())
    r = client.post(URL, json={**BASE, "currentBalance": "1.00"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"
    assert session.calls == []


def test_patch_changes_only_sent_fields(serve):
    client, use = serve
    account = stored(AccountType.SAVINGS, Decimal("45000.00"), date(2026, 11, 30))
    use(FakeSession(existing=account))
    r = client.patch(f"{URL}/{account.id}", json={"isActive": False})
    assert r.status_code == 200
    j = r.json()
    assert list(j) == ACCOUNT_KEYS
    assert j["isActive"] is False and j["name"] == "Old name"
    assert j["currentBalance"] == "45000.00" and j["balanceAsOf"] == "2026-11-30"


def test_patch_balance_example_from_contract(serve):
    client, use = serve
    account = stored()
    use(FakeSession(existing=account))
    r = client.patch(
        f"{URL}/{account.id}", json={"currentBalance": "84250.00", "balanceAsOf": "2026-12-02"}
    )
    assert r.status_code == 200
    assert r.json()["currentBalance"] == "84250.00" and r.json()["balanceAsOf"] == "2026-12-02"


def test_patch_other_users_account_is_404(serve):
    client, use = serve
    use(FakeSession(existing=None))  # the user-scoped lookup finds nothing
    r = client.patch(f"{URL}/{uuid.uuid4()}", json={"name": "x"})
    assert r.status_code == 404
    assert r.json() == {
        "error": {"code": "ACCOUNT_NOT_FOUND", "message": "Account not found", "details": None}
    }


def test_patch_invalid_id_is_422(serve):
    client, use = serve
    use(FakeSession())
    assert client.patch(f"{URL}/not-a-uuid", json={"name": "x"}).status_code == 422


def test_unknown_query_parameter_rejected(serve):
    client, use = serve
    use(FakeSession())
    r = client.post(f"{URL}?userId={USER_B}", json=BASE)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "UNKNOWN_QUERY_PARAMETER"


def test_requires_authentication(client):
    app.dependency_overrides[get_db] = lambda: None
    try:
        r_post = client.post(URL, json=BASE)
        r_patch = client.patch(f"{URL}/{uuid.uuid4()}", json={"name": "x"})
    finally:
        app.dependency_overrides.pop(get_db, None)
    for r in (r_post, r_patch):
        assert r.status_code == 401
        assert r.json()["error"]["code"] == "NOT_AUTHENTICATED"


def test_get_accounts_keeps_existing_fields_and_appends_balance(serve):
    client, use = serve
    use(FakeSession(existing=stored(AccountType.LOAN, Decimal("-250000.00"), date(2026, 11, 1))))
    r = client.get(URL)
    assert r.status_code == 200
    item = r.json()["items"][0]
    assert list(item) == ACCOUNT_KEYS  # the 6 v0.3 fields first, in order, then the 2 new ones
    assert item["currentBalance"] == "-250000.00" and item["balanceAsOf"] == "2026-11-01"


def test_openapi_documents_accounts(client):
    spec = client.get("/openapi.json").json()
    post = spec["paths"][URL]["post"]
    patch = spec["paths"][f"{URL}/{{account_id}}"]["patch"]
    assert "get" in spec["paths"][URL]
    assert "201" in post["responses"] and post.get("security")
    assert {"200", "404", "422"} <= set(patch["responses"]) and patch.get("security")
    assert list(spec["components"]["schemas"]["AccountOut"]["properties"]) == ACCOUNT_KEYS
