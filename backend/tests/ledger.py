"""Pure test helpers for engine tests: build TxnRecord histories without a database.

All ids are deterministic (uuid5 from a counter), so failures are reproducible.
"""

import itertools
import uuid
from datetime import date, timedelta
from decimal import Decimal

from app.core.time import add_months
from app.engines.analytics import TxnRecord
from app.engines.schedule import clamped
from app.models.enums import PaymentMode, TxnType

_NS = uuid.UUID("0e7d6c5b-4a39-4281-9f7e-6d5c4b3a2918")
_counter = itertools.count(1)


def new_id() -> uuid.UUID:
    return uuid.uuid5(_NS, str(next(_counter)))


def txn(
    d: date,
    amount: str | Decimal,
    merchant: str | None = None,
    txn_type: TxnType = TxnType.EXPENSE,
    **extra,
) -> TxnRecord:
    extra.setdefault("id", new_id())
    extra.setdefault("payment_mode", PaymentMode.UPI)
    return TxnRecord(txn_date=d, txn_type=txn_type, amount=Decimal(amount), merchant=merchant,
                     **extra)  # fmt: skip


def monthly(
    merchant: str,
    amounts: list[str],
    first_month: date,
    day: int,
    txn_type: TxnType = TxnType.EXPENSE,
    jitter: list[int] | None = None,
    **extra,
) -> list[TxnRecord]:
    """One payment per month starting at first_month, on `day` (clamped) plus optional
    per-payment jitter in days."""
    out = []
    for i, amount in enumerate(amounts):
        month = add_months(first_month, i)
        d = clamped(month.year, month.month, day) + timedelta(days=(jitter or [0] * 99)[i])
        out.append(txn(d, amount, merchant, txn_type, **extra))
    return out


def weekly(merchant: str, amounts: list[str], first: date, **extra) -> list[TxnRecord]:
    return [txn(first + timedelta(weeks=i), a, merchant, **extra) for i, a in enumerate(amounts)]
