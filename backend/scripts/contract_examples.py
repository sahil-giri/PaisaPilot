"""Print the response examples used in docs/API_CONTRACT.md.

They are computed by the real analytics engine and response schemas over the deterministic demo
dataset (as of 2 Dec 2026), so the documented numbers are what the API returns for demo data.
No database needed. Run from backend/:

    python -m scripts.contract_examples
"""

import json
import uuid
from datetime import UTC, date, datetime

from app.api.v1.analytics import build_categories, build_summary, build_trends
from app.demo.generator import generate_demo_dataset
from app.engines.analytics import CategoryInfo, TxnRecord
from app.models.enums import TxnSource, TxnType
from app.models.system_categories import SYSTEM_CATEGORIES, SYSTEM_CATEGORIES_BY_SLUG
from app.schemas.category import CategorySummary
from app.schemas.transaction import TransactionOut

AS_OF = date(2026, 12, 2)
EXAMPLE_NS = uuid.UUID("0b0e1f2a-3c4d-4e5f-8a9b-0c1d2e3f4a5b")


def _show(title: str, model) -> None:
    print(f"\n### {title}\n")
    print(json.dumps(model.model_dump(mode="json"), indent=2, ensure_ascii=False))


def main() -> None:
    data = generate_demo_dataset(AS_OF)
    lookup = {c.id: CategoryInfo(c.slug, c.name, c.group) for c in SYSTEM_CATEGORIES}
    records = [
        TxnRecord(t.txn_date, t.txn_type, t.amount, SYSTEM_CATEGORIES_BY_SLUG[t.category_slug].id,
                  t.merchant)
        for t in data.transactions
    ]  # fmt: skip
    nov = [r for r in records if date(2026, 11, 1) <= r.txn_date <= date(2026, 11, 30)]

    _show("summary Nov 2026", build_summary(nov, date(2026, 11, 1), date(2026, 11, 30), 5))
    _show(
        "categories Nov 2026 expense",
        build_categories(nov, lookup, date(2026, 11, 1), date(2026, 11, 30), TxnType.EXPENSE),
    )
    _show("trends 6 months to 2026-11", build_trends(records, date(2026, 11, 1), 6))

    swiggy = next(t for t in data.transactions if t.merchant == "Swiggy")
    cat = SYSTEM_CATEGORIES_BY_SLUG[swiggy.category_slug]
    ts = datetime(2026, 11, 15, 9, 30, tzinfo=UTC)
    _show(
        "transaction",
        TransactionOut(
            id=uuid.uuid5(EXAMPLE_NS, "txn"),
            txn_type=swiggy.txn_type,
            amount=swiggy.amount,
            txn_date=swiggy.txn_date,
            description=swiggy.description,
            merchant=swiggy.merchant,
            category=CategorySummary(
                id=cat.id, slug=cat.slug, name=cat.name, kind=cat.kind, group=cat.group
            ),
            account_id=uuid.uuid5(EXAMPLE_NS, "account"),
            payment_mode=swiggy.payment_mode,
            reference=None,
            notes=None,
            source=TxnSource.MANUAL,
            recurring_payment_id=None,
            created_at=ts,
            updated_at=ts,
        ),
    )
    print("\n### demo counts\n")
    print(len(data.transactions), "transactions from", data.start_date, "to", data.end_date)
    print("\n### category ids\n")
    for c in SYSTEM_CATEGORIES:
        print(f"| `{c.slug}` | {c.name} | {c.kind.value} | {c.group} | `{c.id}` |")


if __name__ == "__main__":
    main()
