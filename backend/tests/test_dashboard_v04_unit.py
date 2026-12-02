"""Dashboard contract v0.4: the Phase 2 parts (health score, upcoming bills, leaks), their
availability rules and reason codes. No database: the M1, M3 and M5 services are faked."""

import uuid
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from app.api.deps import get_current_user
from app.db.session import get_db
from app.engines.dashboard import build_dashboard
from app.main import app
from app.models.enums import RecurringKind, TxnType
from app.services import dashboard as svc
from tests.test_dashboard_engine import AS_OF, FIXTURE_A, LOOKUP

URL = "/api/v1/dashboard/overview"
USER = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee")
RP = uuid.uuid4()


def factor(fid, score, available=True):
    return SimpleNamespace(
        id=fid,
        label=fid.replace("_", " ").title(),
        score=score,
        note=f"{fid} note",
        available=available,
    )


HEALTH = SimpleNamespace(
    score=72,
    band="steady",
    change_from_last_month=3,
    factors=[
        factor("savings_rate", 71),
        factor("emi_burden", 76),
        factor("budget_adherence", None, False),
    ],
)


def bill(day, status, txn_type=TxnType.EXPENSE, amount="649.00", kind=RecurringKind.SUBSCRIPTION):
    return SimpleNamespace(
        id=f"{RP}:2026-11-{day:02d}",
        recurring_payment_id=RP,
        name="Netflix",
        kind=kind,
        txn_type=txn_type,
        due_date=date(2026, 11, day),
        amount=D(amount),
        amount_is_estimate=False,
        status=status,
    )


BILLS = SimpleNamespace(
    items=[
        bill(15, "overdue"),
        bill(1, "paid", TxnType.INCOME, "120000.00", RecurringKind.SALARY),
        bill(18, "paid"),
        bill(25, "due_soon", amount="28000.00", kind=RecurringKind.RENT),
        bill(30, "scheduled", TxnType.INCOME, "5000.00", RecurringKind.OTHER),
    ]
)
LEAKS = SimpleNamespace(
    actual_monthly_total=D("740.00"),
    items=[
        SimpleNamespace(
            id="price_rise:x",
            title="Netflix price went up",
            description="d1",
            kind="subscription",
            amount=D("150.00"),
            basis="actual_cost_change",
        ),
        SimpleNamespace(
            id="duplicate:y",
            title="Possible duplicate charge",
            description="d2",
            kind="duplicate",
            amount=D("1249.00"),
            basis="possible_duplicate_charge",
        ),
    ],
)


def response(parts):
    return svc.overview_response(build_dashboard(FIXTURE_A, AS_OF, LOOKUP), parts).model_dump(
        mode="json", by_alias=True
    )


def test_all_parts_available():
    body = response(svc.Phase2Parts(health=HEALTH, bills=BILLS, leaks=LEAKS))
    assert body["availability"] == {
        "healthScore": True,
        "upcomingBills": True,
        "leaks": True,
        "reasons": {"healthScore": None, "upcomingBills": None, "leaks": None},
    }
    assert body["healthScore"] == {
        "score": 72,
        "band": "steady",
        "changeFromLastMonth": 3,
        "factors": [
            {
                "id": "savings_rate",
                "label": "Savings Rate",
                "score": 71,
                "note": "savings_rate note",
            },
            {"id": "emi_burden", "label": "Emi Burden", "score": 76, "note": "emi_burden note"},
        ],
    }
    # paid bills and income are left out; overdue and upcoming outflows stay, oldest first
    assert [(b["dueDate"], b["status"], b["kind"]) for b in body["upcomingBills"]] == [
        ("2026-11-15", "overdue", "subscription"),
        ("2026-11-25", "due_soon", "rent"),
    ]
    assert body["upcomingBills"][0] == {
        "id": f"{RP}:2026-11-15",
        "recurringPaymentId": str(RP),
        "name": "Netflix",
        "kind": "subscription",
        "dueDate": "2026-11-15",
        "amount": "649.00",
        "amountIsEstimate": False,
        "status": "overdue",
    }
    assert body["upcomingBillsTotal"] == "28649.00"
    assert body["leaks"] == [
        {
            "id": "price_rise:x",
            "title": "Netflix price went up",
            "description": "d1",
            "kind": "subscription",
            "estimatedMonthlyLoss": "150.00",
            "basis": "actual_cost_change",
        },
        {
            "id": "duplicate:y",
            "title": "Possible duplicate charge",
            "description": "d2",
            "kind": "duplicate",
            "estimatedMonthlyLoss": "1249.00",
            "basis": "possible_duplicate_charge",
        },
    ]
    assert body["leaksMonthlyTotal"] == "740.00"  # possible duplicates are not counted
    assert body["algorithmVersion"] == "dashboard-1.1"


def test_health_without_a_score_is_unavailable():
    no_score = SimpleNamespace(score=None, band=None, change_from_last_month=None, factors=[])
    body = response(svc.Phase2Parts(health=no_score, bills=None, leaks=None))
    assert body["healthScore"] is None
    assert body["availability"]["healthScore"] is False
    assert body["availability"]["reasons"]["healthScore"] == "insufficient_data"


def test_available_but_empty_sections():
    body = response(
        svc.Phase2Parts(
            health=None,
            bills=SimpleNamespace(items=[]),
            leaks=SimpleNamespace(items=[], actual_monthly_total=D("0.00")),
        )
    )
    assert body["availability"]["upcomingBills"] is True and body["upcomingBills"] == []
    assert body["upcomingBillsTotal"] == "0.00"
    assert body["availability"]["leaks"] is True and body["leaks"] == []
    assert body["leaksMonthlyTotal"] == "0.00"
    assert body["availability"]["reasons"] == {
        "healthScore": "insufficient_data",
        "upcomingBills": None,
        "leaks": None,
    }


def test_v03_figures_are_unchanged_by_phase2_parts():
    before = response(svc.UNAVAILABLE)
    after = response(svc.Phase2Parts(health=HEALTH, bills=BILLS, leaks=LEAKS))
    for key in ("thisMonth", "netSurplusThisMonth", "cashflow", "spendingByCategory", "asOf"):
        assert before[key] == after[key]


# ---------- availability rules (which services are called) ------------------------------------


@pytest.fixture
def fakes(monkeypatch):
    calls = []
    tracked = {"rows": []}
    monkeypatch.setattr(svc.recurring_svc, "_tracked_rows", lambda db, u: tracked["rows"])
    monkeypatch.setattr(
        svc.health_svc, "health_score", lambda db, u, a: calls.append(("health", u, a)) or HEALTH
    )
    monkeypatch.setattr(
        svc.recurring_svc,
        "upcoming",
        lambda db, u, days, a: calls.append(("bills", u, days, a)) or BILLS,
    )
    monkeypatch.setattr(
        svc.insights_svc, "leaks", lambda db, u, m, a: calls.append(("leaks", u, m, a)) or LEAKS
    )
    return calls, tracked


def test_phase2_parts_with_everything(fakes):
    calls, tracked = fakes
    tracked["rows"] = [SimpleNamespace(is_active=True)]
    parts = svc.phase2_parts(None, USER, AS_OF, FIXTURE_A)
    assert (parts.health, parts.bills, parts.leaks) == (HEALTH, BILLS, LEAKS)
    assert calls == [
        ("health", USER, AS_OF),
        ("bills", USER, 30, AS_OF),
        ("leaks", USER, date(2026, 11, 1), AS_OF),
    ]


def test_phase2_parts_without_tracked_payments_or_history(fakes):
    calls, tracked = fakes
    tracked["rows"] = [SimpleNamespace(is_active=False)]
    only_this_month = [r for r in FIXTURE_A if r.txn_date >= date(2026, 10, 1)]
    parts = svc.phase2_parts(None, USER, AS_OF, only_this_month)  # 1 full month (October)
    assert parts.bills is None and parts.leaks is None
    assert [c[0] for c in calls] == ["health"]


def test_full_months_with_activity():
    assert svc.full_months_with_activity(FIXTURE_A, AS_OF) == 5
    assert svc.full_months_with_activity([], AS_OF) == 0


# ---------- over HTTP ----------


def test_http_v04_response(client, monkeypatch):
    monkeypatch.setattr(svc, "fetch_records", lambda db, u, s, e: FIXTURE_A)
    monkeypatch.setattr(svc, "category_lookup", lambda db, u: LOOKUP)
    monkeypatch.setattr(svc, "today_ist", lambda: AS_OF)
    seen = []
    monkeypatch.setattr(
        svc,
        "phase2_parts",
        lambda db, u, a, records: (
            seen.append(u) or svc.Phase2Parts(health=HEALTH, bills=BILLS, leaks=LEAKS)
        ),
    )
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=USER)
    app.dependency_overrides[get_db] = lambda: None
    try:
        body = client.get(URL).json()
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)
    assert seen == [USER]
    assert body["availability"]["upcomingBills"] is True and len(body["leaks"]) == 2
    assert list(body) == [
        "asOf",
        "currency",
        "availability",
        "healthScore",
        "thisMonth",
        "netSurplusThisMonth",
        "cashflow",
        "spendingByCategory",
        "upcomingBills",
        "upcomingBillsTotal",
        "leaks",
        "leaksMonthlyTotal",
        "algorithmVersion",
    ]


def test_openapi_documents_v04_fields(client):
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    assert "reasons" in schemas["DashboardAvailability"]["properties"]
    assert "basis" in schemas["DashboardMoneyLeak"]["properties"]
