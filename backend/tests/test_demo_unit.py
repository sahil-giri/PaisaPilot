"""Demo data: generator properties and dev-endpoint/CLI guards. No database."""

import uuid
from collections import defaultdict
from datetime import date
from decimal import Decimal
from itertools import pairwise

import pytest

from app.api.deps import get_current_user
from app.core.config import Settings
from app.db.session import get_db
from app.demo import seed
from app.demo.generator import CARD, generate_demo_dataset, next_due
from app.engines.analytics import TxnRecord, compute_totals, monthly_trends
from app.main import app
from app.models.enums import PaymentMode, TxnType
from app.models.system_categories import SYSTEM_CATEGORIES_BY_SLUG
from app.services import demo as demo_svc

TODAY = date(2026, 12, 2)
DATA = generate_demo_dataset(TODAY)
FULL_MONTHS = [date(2026, m, 1) for m in range(6, 12)]  # Jun-Nov 2026


def _by_month():
    out = defaultdict(list)
    for t in DATA.transactions:
        out[t.txn_date.replace(day=1)].append(t)
    return out


def _records(txns):
    return [TxnRecord(t.txn_date, t.txn_type, t.amount, None, t.merchant) for t in txns]


# ---------- generator ------------------------------------------------------------------


def test_deterministic():
    assert generate_demo_dataset(TODAY) == DATA
    assert generate_demo_dataset(TODAY, seed=7) != DATA


def test_past_months_do_not_change_when_generated_later():
    later = generate_demo_dataset(date(2027, 1, 15), months=7)
    june_now = [t for t in DATA.transactions if t.txn_date.month == 6]
    june_later = [t for t in later.transactions if (t.txn_date.year, t.txn_date.month) == (2026, 6)]
    assert june_now == june_later


def test_window_and_no_future_dates():
    assert DATA.start_date == date(2026, 6, 1)
    assert min(t.txn_date for t in DATA.transactions) >= DATA.start_date
    assert max(t.txn_date for t in DATA.transactions) <= TODAY


def test_amounts_are_positive_two_place_decimals():
    for t in DATA.transactions:
        assert isinstance(t.amount, Decimal)
        assert t.amount > 0
        assert t.amount == t.amount.quantize(Decimal("0.01"))
        assert t.amount.as_tuple().exponent == -2


def test_categories_exist_and_match_transaction_type():
    for t in DATA.transactions:
        assert SYSTEM_CATEGORIES_BY_SLUG[t.category_slug].kind == t.txn_type, t


@pytest.mark.parametrize("month", FULL_MONTHS)
def test_every_full_month_has_the_required_items(month):
    txns = _by_month()[month]
    slugs = {t.category_slug for t in txns}
    assert {
        "salary",
        "rent",
        "loan_emi",
        "sip_mutual_funds",
        "electricity",
        "groceries",
        "food_delivery",
        "shopping",
        "mobile_internet",
    } <= slugs
    assert sum(1 for t in txns if t.payment_mode == PaymentMode.UPI) >= 10
    salary = [t for t in txns if t.category_slug == "salary"]
    assert [s.amount for s in salary] == [Decimal("120000.00")]
    assert any(t.category_slug == "loan_emi" and t.amount == Decimal("32500.00") for t in txns)


def test_sip_is_investment_and_card_bill_is_transfer():
    for t in DATA.transactions:
        if t.category_slug == "sip_mutual_funds":
            assert t.txn_type == TxnType.INVESTMENT
        if t.category_slug == "credit_card_payment":
            assert t.txn_type == TxnType.TRANSFER


def test_card_bill_equals_previous_months_card_spend():
    months = _by_month()
    # Bills are paid on the 3rd; with TODAY = 2 Dec the December bill isn't due yet.
    assert not [t for t in months[date(2026, 12, 1)] if t.category_slug == "credit_card_payment"]
    for prev, cur in pairwise(FULL_MONTHS):
        spend = sum(
            (
                t.amount
                for t in months[prev]
                if t.account_key == CARD and t.txn_type == TxnType.EXPENSE
            ),
            Decimal("0"),
        )
        bills = [t for t in months[cur] if t.category_slug == "credit_card_payment"]
        assert [b.amount for b in bills] == [spend]


def test_demo_finances_are_plausible():
    for row in monthly_trends(_records(DATA.transactions), date(2026, 11, 1), 6):
        t = row.totals
        assert t.income == Decimal("120000.00")
        assert t.investments == Decimal("15000.00")
        assert Decimal("70000") < t.expenses < Decimal("110000")
        assert t.savings_rate is not None and Decimal("0.05") < t.savings_rate < Decimal("0.40")


def test_transfers_do_not_inflate_expenses_in_demo():
    totals = compute_totals(_records(DATA.transactions))
    no_transfers = compute_totals(
        _records([t for t in DATA.transactions if t.txn_type != TxnType.TRANSFER])
    )
    assert totals.expenses == no_transfers.expenses
    assert totals.transfers > 0


def test_next_due():
    assert next_due(5, date(2026, 12, 2)) == date(2026, 12, 5)
    assert next_due(1, date(2026, 12, 2)) == date(2027, 1, 1)
    assert next_due(31, date(2027, 2, 10)) == date(2027, 2, 28)


def test_months_bounds():
    with pytest.raises(ValueError):
        generate_demo_dataset(TODAY, months=0)


# ---------- guards ---------------------------------------------------------------------


class _FakeUser:
    id = uuid.UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc")


def _dev_settings():
    return Settings(_env_file=None, environment="development", jwt_secret_key="x" * 40)


def test_dev_endpoint_is_404_outside_development(client):
    r = client.post("/api/v1/dev/demo-data", json={})
    assert r.status_code == 404  # even without a token: it simply doesn't exist here


def test_dev_endpoint_hidden_from_openapi_outside_development(client):
    assert "/api/v1/dev/demo-data" not in client.get("/openapi.json").json()["paths"]


@pytest.fixture
def dev_client(client, monkeypatch):
    monkeypatch.setattr(demo_svc, "get_settings", _dev_settings)
    app.dependency_overrides[get_current_user] = lambda: _FakeUser()
    app.dependency_overrides[get_db] = lambda: None
    yield client
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(get_db, None)


@pytest.mark.parametrize("confirm", [None, "", "reset demo data", "yes"])
def test_reset_requires_exact_confirmation(dev_client, confirm):
    r = dev_client.post("/api/v1/dev/demo-data", json={"reset": True, "confirm": confirm})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "CONFIRMATION_REQUIRED"


def test_dev_endpoint_rejects_unknown_fields(dev_client):
    r = dev_client.post("/api/v1/dev/demo-data", json={"user_id": str(uuid.uuid4())})
    assert r.status_code == 422  # cannot target another user


def test_service_refuses_outside_development():
    with pytest.raises(demo_svc.AppError) as exc:
        demo_svc.load_demo_data(None, _FakeUser.id, TODAY)  # type: ignore[arg-type]
    assert exc.value.status_code == 404


def test_cli_refuses_outside_development(capsys):
    assert seed.main(["--email", "demo@paisapilot.local"]) == 2
    assert "ENVIRONMENT=development" in capsys.readouterr().out


def test_cli_refuses_without_database(monkeypatch, capsys):
    monkeypatch.setattr(seed, "get_settings", _dev_settings)
    monkeypatch.setattr(seed, "get_engine", lambda: None)
    assert seed.main(["--email", "demo@paisapilot.local"]) == 2
    assert "DATABASE_URL" in capsys.readouterr().out
