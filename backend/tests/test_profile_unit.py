"""GET / PUT /api/v1/profile (M0 contract v0.2): validation, upsert statement, HTTP. No database.

The session is an in-memory fake, so these tests prove request rules, the SQL that is built and
the endpoint wiring. Real PostgreSQL behaviour (the upsert itself, the xmax insert flag and
concurrent first PUTs) is covered by integration tests on the test branch, not here.
"""

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.api.deps import get_current_user
from app.api.v1.profile import upsert_status
from app.db.session import get_db
from app.main import app
from app.models.enums import IncomeType, RiskAppetite, TaxRegime
from app.schemas.profile import ProfileOut, ProfileUpdate
from app.services import profile as svc

URL = "/api/v1/profile"
USER_A = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
NOW = datetime(2026, 12, 2, 9, 30, tzinfo=UTC)
FULL = {
    "monthlyIncome": "120000.00", "incomeType": "salaried", "dependents": 1, "cityTier": 1,
    "taxRegime": "new", "riskAppetite": "moderate", "emergencyFundTargetMonths": 6,
    "lowBalanceThreshold": "10000.00",
}  # fmt: skip
PROFILE_KEYS = [
    "exists", "monthlyIncome", "incomeType", "dependents", "cityTier", "taxRegime",
    "riskAppetite", "emergencyFundTargetMonths", "lowBalanceThreshold", "createdAt", "updatedAt",
]  # fmt: skip
NULLABLE_FIELDS = (
    "income_type", "city_tier", "tax_regime", "risk_appetite", "low_balance_threshold",
)  # fmt: skip


def compiled(stmt) -> str:
    sql = stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})
    return " ".join(str(sql).split())


class FakeSession:
    """Records calls. `scalar` returns `existing` (GET); `execute` returns `returned` (PUT)."""

    def __init__(self, existing=None, returned=None):
        self.existing, self.returned, self.calls = existing, returned, []

    def scalar(self, stmt):
        self.calls.append(("scalar", stmt))
        return self.existing

    def execute(self, stmt):
        self.calls.append(("execute", stmt))
        return SimpleNamespace(one_or_none=lambda: self.returned)

    def commit(self):
        self.calls.append(("commit", None))

    def add(self, *a):
        self.calls.append(("add", a))

    @property
    def kinds(self):
        return [k for k, _ in self.calls]


class _FakeUser:
    id = USER_A


def stored_row(inserted, updated=NOW, **over):
    values = {
        "monthly_income": Decimal("120000.00"), "income_type": IncomeType.SALARIED,
        "dependents": 1, "city_tier": 1, "tax_regime": TaxRegime.NEW,
        "risk_appetite": RiskAppetite.MODERATE, "emergency_fund_target_months": 6,
        "low_balance_threshold": Decimal("10000.00"),
    }  # fmt: skip
    values.update(over)
    return SimpleNamespace(
        id=uuid.uuid4(), user_id=USER_A, is_demo=False, created_at=NOW, updated_at=updated,
        inserted=inserted, **values,
    )  # fmt: skip


@pytest.fixture
def serve(client):
    """Authenticated client backed by the given fake session."""

    def _serve(session):
        app.dependency_overrides[get_db] = lambda: session
        return session

    app.dependency_overrides[get_current_user] = lambda: _FakeUser()
    yield client, _serve
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(get_db, None)


# ---------- request validation ------------------------------------------------------------


def test_empty_body_gives_defaults():
    p = ProfileUpdate.model_validate({})
    assert p.dependents == 0 and p.emergency_fund_target_months == 6
    assert p.monthly_income is None
    assert all(getattr(p, f) is None for f in NULLABLE_FIELDS)


def test_full_body_accepted():
    p = ProfileUpdate.model_validate(FULL)
    assert p.monthly_income == Decimal("120000.00")
    assert p.tax_regime == TaxRegime.NEW and p.income_type == IncomeType.SALARIED


@pytest.mark.parametrize(
    "body",
    [
        {"dependents": -1}, {"dependents": 21}, {"dependents": None}, {"dependents": "2"},
        {"dependents": True}, {"cityTier": 0}, {"cityTier": 4},
        {"emergencyFundTargetMonths": 0}, {"emergencyFundTargetMonths": 25},
        {"monthlyIncome": "-1.00"}, {"monthlyIncome": 1200.5},
        {"lowBalanceThreshold": "-5.00"}, {"lowBalanceThreshold": "1.005"},
        {"incomeType": "pensioner"}, {"riskAppetite": "yolo"}, {"taxRegime": "flat"},
        {"monthly_income": "1.00"}, {"userId": str(USER_A)}, {"isDemo": True},
    ],
)  # fmt: skip
def test_invalid_body_rejected(body):
    with pytest.raises(ValidationError):
        ProfileUpdate.model_validate(body)


@pytest.mark.parametrize(
    "body",
    [
        {"dependents": 0}, {"dependents": 20}, {"cityTier": 1}, {"cityTier": 3},
        {"emergencyFundTargetMonths": 1}, {"emergencyFundTargetMonths": 24},
        {"lowBalanceThreshold": "0.00"},
    ],
)  # fmt: skip
def test_boundaries_accepted(body):
    ProfileUpdate.model_validate(body)


def test_integer_money_accepted_and_normalised():
    assert ProfileUpdate.model_validate({"monthlyIncome": 50000}).monthly_income == Decimal(
        "50000.00"
    )


# ---------- the upsert statement (compiled only, never executed) --------------------------


def test_upsert_statement_shape():
    sql = compiled(svc.upsert_statement(USER_A, ProfileUpdate.model_validate(FULL)))
    assert sql.startswith("INSERT INTO financial_profiles")
    assert "ON CONFLICT ON CONSTRAINT uq_financial_profiles_user_id DO UPDATE SET" in sql
    set_clause = sql.split("DO UPDATE SET", 1)[1].split(" WHERE ", 1)[0].replace(" ", "")
    set_cols = {part.split("=")[0] for part in set_clause.split(",")}
    assert set_cols == {
        "monthly_income", "income_type", "dependents", "city_tier", "tax_regime",
        "risk_appetite", "emergency_fund_target_months", "low_balance_threshold", "updated_at",
    }  # fmt: skip
    # id, user_id, is_demo and created_at are never overwritten by an update
    assert not ({"id", "user_id", "is_demo", "created_at"} & set_cols)
    assert "updated_at=now()" in set_clause
    assert all(f"{c}=excluded.{c}" in set_clause for c in set_cols - {"updated_at"})
    assert "(xmax = 0) AS inserted" in sql.split("RETURNING", 1)[1]


def test_upsert_inserts_real_data_for_the_caller():
    params = (
        svc.upsert_statement(USER_A, ProfileUpdate.model_validate(FULL))
        .compile(dialect=postgresql.dialect())
        .params
    )
    assert params["is_demo"] is False
    assert params["user_id"] == USER_A
    assert params["monthly_income"] == Decimal("120000.00")


def test_upsert_status_mapping():
    assert upsert_status(True) == 201
    assert upsert_status(False) == 200


# ---------- HTTP ----------------------------------------------------------------------------


def test_get_without_profile_returns_defaults_and_writes_nothing(serve):
    client, use = serve
    session = use(FakeSession(existing=None))
    r = client.get(URL)
    assert r.status_code == 200
    assert r.json() == {
        "exists": False, "monthlyIncome": None, "incomeType": None, "dependents": 0,
        "cityTier": None, "taxRegime": None, "riskAppetite": None,
        "emergencyFundTargetMonths": 6, "lowBalanceThreshold": None, "createdAt": None,
        "updatedAt": None,
    }  # fmt: skip
    assert session.kinds == ["scalar"]
    assert ProfileOut.defaults().exists is False


def test_get_is_scoped_to_the_caller(serve):
    client, use = serve
    session = use(FakeSession(existing=None))
    client.get(URL)
    sql = compiled(session.calls[0][1]).replace("::UUID", "")
    assert f"financial_profiles.user_id = '{USER_A}'" in sql


def test_get_existing_profile(serve):
    client, use = serve
    use(FakeSession(existing=stored_row(inserted=False)))
    r = client.get(URL)
    body = r.json()
    assert r.status_code == 200 and list(body) == PROFILE_KEYS
    assert body["exists"] is True and body["monthlyIncome"] == "120000.00"
    assert body["lowBalanceThreshold"] == "10000.00"
    assert body["createdAt"] == "2026-12-02T09:30:00Z"
    assert "isDemo" not in body and "userId" not in body and "id" not in body


def test_first_put_returns_201(serve):
    client, use = serve
    session = use(FakeSession(returned=stored_row(inserted=True)))
    r = client.put(URL, json=FULL)
    assert r.status_code == 201
    assert r.json() == {
        "exists": True, "monthlyIncome": "120000.00", "incomeType": "salaried", "dependents": 1,
        "cityTier": 1, "taxRegime": "new", "riskAppetite": "moderate",
        "emergencyFundTargetMonths": 6, "lowBalanceThreshold": "10000.00",
        "createdAt": "2026-12-02T09:30:00Z", "updatedAt": "2026-12-02T09:30:00Z",
    }  # fmt: skip
    assert session.kinds == ["execute", "commit"]
    sent = session.calls[0][1].compile(dialect=postgresql.dialect()).params
    assert sent["user_id"] == USER_A


def test_later_put_returns_200_and_replaces_whole_profile(serve):
    client, use = serve
    later = datetime(2026, 12, 3, 8, 0, tzinfo=UTC)
    row = stored_row(
        inserted=False, updated=later, monthly_income=Decimal("125000.00"), dependents=0,
        **dict.fromkeys(NULLABLE_FIELDS),
    )  # fmt: skip
    session = use(FakeSession(returned=row))
    r = client.put(URL, json={"monthlyIncome": "125000.00"})
    assert r.status_code == 200
    assert r.json()["updatedAt"] == "2026-12-03T08:00:00Z"
    p = session.calls[0][1].compile(dialect=postgresql.dialect()).params
    assert p["monthly_income"] == Decimal("125000.00")
    assert p["dependents"] == 0 and p["emergency_fund_target_months"] == 6
    assert all(p[f] is None for f in NULLABLE_FIELDS)


def test_put_without_body_is_422(serve):
    client, use = serve
    use(FakeSession())
    r = client.put(URL)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_invalid_put_uses_error_envelope_with_camel_case_fields(serve):
    client, use = serve
    session = use(FakeSession())
    r = client.put(URL, json={"dependents": 21, "monthlyIncome": 1.5})
    assert r.status_code == 422
    error = r.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert {"body.dependents", "body.monthlyIncome"} <= {d["field"] for d in error["details"]}
    assert session.calls == []


def test_body_cannot_choose_the_user(serve):
    client, use = serve
    session = use(FakeSession())
    r = client.put(URL, json={"userId": str(uuid.uuid4())})
    assert r.status_code == 422
    assert session.calls == []


@pytest.mark.parametrize("method", ["get", "put"])
def test_unknown_query_parameter_rejected(serve, method):
    client, use = serve
    use(FakeSession())
    r = getattr(client, method)(f"{URL}?userId=x", **({"json": FULL} if method == "put" else {}))
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "UNKNOWN_QUERY_PARAMETER"


@pytest.mark.parametrize("method", ["get", "put"])
def test_requires_authentication(client, method):
    app.dependency_overrides[get_db] = lambda: None
    try:
        kwargs = {"json": FULL} if method == "put" else {}
        r = getattr(client, method)(URL, **kwargs)
        r_bad = getattr(client, method)(
            URL, headers={"Authorization": "Bearer not.a.jwt"}, **kwargs
        )
    finally:
        app.dependency_overrides.pop(get_db, None)
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "NOT_AUTHENTICATED"
    assert r.headers.get("www-authenticate") == "Bearer"
    assert r_bad.status_code == 401


def test_openapi_documents_profile(client):
    spec = client.get("/openapi.json").json()
    ops = spec["paths"][URL]
    assert set(ops) == {"get", "put"}
    assert all(op.get("security") for op in ops.values())
    assert {"200", "201"} <= set(ops["put"]["responses"])
    assert list(spec["components"]["schemas"]["ProfileOut"]["properties"]) == PROFILE_KEYS
