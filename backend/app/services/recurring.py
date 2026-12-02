"""Recurring payments (M1): CRUD, candidates, confirmation and upcoming bills. Every query is
scoped to the authenticated user; another user's payment is reported as 404."""

from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.money import format_inr, format_money, quantize_money, ratio_to_json
from app.core.time import today_ist
from app.db.financial_scope import financial_select, get_financial_owned
from app.db.scoping import owned_columns_select, owned_select
from app.engines import recurring as engine
from app.engines import schedule
from app.engines.merchant import base_key, key_base, with_suffix
from app.models.enums import Frequency, RecurringSource, TxnSource, TxnType
from app.models.recurring import RecurringPayment
from app.models.transaction import Transaction
from app.schemas.common import Alert
from app.schemas.recurring import (
    AmountChangeOut,
    BillOut,
    CandidateConfirm,
    CandidateList,
    CandidateOut,
    RecurringCreate,
    RecurringList,
    RecurringOut,
    RecurringUpdate,
    UpcomingBills,
)
from app.services.analytics import category_lookup, fetch_ledger
from app.services.transactions import _check_account, _check_category_matches, _resolve_category


def _not_found() -> AppError:
    return AppError(404, "RECURRING_NOT_FOUND", "Recurring payment not found")


def _duplicate(existing_id: UUID) -> AppError:
    return AppError(
        409,
        "RECURRING_ALREADY_TRACKED",
        "This recurring payment is already tracked",
        {"recurringPaymentId": str(existing_id)},
    )


def to_tracked(p: RecurringPayment) -> engine.TrackedPayment:
    return engine.TrackedPayment(
        id=p.id, name=p.name, kind=p.kind, txn_type=p.txn_type, amount=p.amount,
        frequency=p.frequency, start_date=p.start_date, day_of_month=p.day_of_month,
        end_date=p.end_date, is_active=p.is_active, merchant=p.merchant,
        account_id=p.account_id, match_key=p.match_key,
    )  # fmt: skip


def _tracked_rows(db: Session, user_id: UUID) -> list[RecurringPayment]:
    stmt = financial_select(RecurringPayment, user_id).order_by(
        RecurringPayment.name, RecurringPayment.id
    )
    return list(db.scalars(stmt))


def _next_due(p: RecurringPayment, as_of: date) -> date | None:
    if not p.is_active:
        return None
    return schedule.next_occurrence(p.frequency, p.start_date, p.day_of_month, as_of, p.end_date)


def to_out(p: RecurringPayment, as_of: date) -> RecurringOut:
    return RecurringOut.model_validate(p).model_copy(update={"next_due_date": _next_due(p, as_of)})


# ---------- rules shared by create, update and confirm -------------------------------------


def _check_schedule(
    frequency: Frequency, day_of_month: int | None, start_date: date, end_date: date | None
) -> int | None:
    """Returns the day of month to store (None for weekly)."""
    if end_date is not None and end_date < start_date:
        raise AppError(422, "INVALID_SCHEDULE", "endDate must be on or after startDate")
    if frequency == Frequency.WEEKLY:
        if day_of_month is not None:
            raise AppError(
                422,
                "INVALID_SCHEDULE",
                "dayOfMonth must be null for weekly payments (they repeat every 7 days from "
                "startDate)",
            )
        return None
    return day_of_month or start_date.day


def _all_tracked_rows(db: Session, user_id: UUID) -> list[RecurringPayment]:
    return list(db.scalars(owned_select(RecurringPayment, user_id)))


def _allocate_key(
    db: Session,
    user_id: UUID,
    *,
    txn_type: TxnType,
    merchant: str | None,
    amount: Decimal,
    slot: schedule.Slot,
    account_id: UUID | None,
    exclude_id: UUID | None = None,
    preferred: str | None = None,
    is_demo: bool = False,
) -> str | None:
    """Matching key for a tracked payment.

    Duplicate (409): another tracked payment with the same type and merchant, an amount within
    15%, the same schedule slot (frequency + day of month within 3 days, or the same weekday)
    and compatible accounts. Anything else is a separate payment and gets a free key: the
    preferred one, the base key, base + slot ("expense:netflix:d05"), base + slot + amount,
    then a numbered suffix. Legitimate separate payments are never refused for a key clash.
    """
    base = base_key(txn_type, merchant)
    if base is None:
        return None
    others = [p for p in _all_tracked_rows(db, user_id) if p.id != exclude_id]
    for p in others:
        if p.is_demo == is_demo and engine.is_same_payment(
            base_key(p.txn_type, p.merchant), p.amount,
            schedule.slot_of(p.frequency, p.day_of_month, p.start_date), p.account_id,
            base, amount, slot, account_id,
        ):  # fmt: skip
            raise _duplicate(p.id)
    used = {p.match_key for p in others if p.match_key}
    with_slot = with_suffix(base, schedule.slot_suffix(slot))
    options = [preferred if preferred and key_base(preferred) == base else None, base, with_slot,
               with_suffix(with_slot, format_money(amount))]  # fmt: skip
    for key in options:
        if key and key not in used:
            return key
    n = 2
    while with_suffix(with_slot, str(n)) in used:
        n += 1
    return with_suffix(with_slot, str(n))


def _save(db: Session, payment: RecurringPayment) -> RecurringPayment:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if "uq_recurring_payments_user_match_key" in str(exc.orig):
            # a concurrent request saved the same payment first
            raise AppError(
                409, "RECURRING_ALREADY_TRACKED", "This recurring payment is already tracked"
            ) from None
        # e.g. the category or account was deleted by another request meanwhile
        raise AppError(
            409, "DATA_CONFLICT", "The data changed while saving; reload and try again"
        ) from None
    db.refresh(payment)
    return payment


# ---------- CRUD ---------------------------------------------------------------------------


def list_recurring(db: Session, user_id: UUID, as_of: date | None = None) -> RecurringList:
    as_of = as_of or today_ist()
    rows = _tracked_rows(db, user_id)
    alerts: list[Alert] = []
    if any(p.is_active for p in rows):
        since = as_of - timedelta(days=engine.ALERT_LOOKBACK_DAYS + 7)
        records = fetch_ledger(db, user_id, since, as_of)
        tracked = [to_tracked(p) for p in rows]
        for t in tracked:
            if not t.is_active:
                continue
            found = engine.latest_amount_change(t, records, tracked, as_of)
            if found:
                alerts.append(_amount_alert(t, *found))
    return RecurringList(items=[to_out(p, as_of) for p in rows], alerts=alerts)


def _amount_alert(
    t: engine.TrackedPayment, change: engine.AmountChange, last: engine.TxnRecord
) -> Alert:
    direction = "more" if change.change > 0 else "less"
    return Alert(
        severity="warning" if change.change > 0 else "info",
        code="RECURRING_AMOUNT_CHANGED",
        message=(
            f"{t.name}: the last payment on {last.txn_date.strftime('%d %b %Y')} was "
            f"{format_inr(change.latest)}, {format_inr(abs(change.change))} {direction} than "
            f"the {format_inr(change.previous)} you track."
        ),
        details={
            "recurringPaymentId": str(t.id),
            "transactionId": str(last.id) if last.id else None,
            "trackedAmount": format_money(change.previous),
            "latestAmount": format_money(change.latest),
            "change": format_money(change.change),
            "changeRatio": ratio_to_json(change.ratio) if change.ratio is not None else None,
        },
    )


def create_recurring(db: Session, user_id: UUID, data: RecurringCreate) -> RecurringPayment:
    txn_type = TxnType(data.txn_type)
    category = _resolve_category(db, user_id, data.category_id)
    _check_category_matches(category, txn_type)
    _check_account(db, user_id, data.account_id)
    day = _check_schedule(data.frequency, data.day_of_month, data.start_date, data.end_date)
    key = _allocate_key(
        db, user_id, txn_type=txn_type, merchant=data.merchant, amount=data.amount,
        slot=schedule.slot_of(data.frequency, day, data.start_date), account_id=data.account_id,
    )  # fmt: skip
    payment = RecurringPayment(
        user_id=user_id,
        is_demo=False,
        source=RecurringSource.MANUAL,
        match_key=key,
        **{**data.model_dump(), "txn_type": txn_type, "day_of_month": day},
    )
    db.add(payment)
    return _save(db, payment)


def update_recurring(
    db: Session, user_id: UUID, payment_id: UUID, data: RecurringUpdate
) -> RecurringPayment:
    payment = get_financial_owned(db, RecurringPayment, payment_id, user_id)
    if payment is None:
        raise _not_found()
    changes = data.model_dump(exclude_unset=True)
    if "txn_type" in changes:
        changes["txn_type"] = TxnType(changes["txn_type"])
    merged = {
        f: changes.get(f, getattr(payment, f))
        for f in ("txn_type", "category_id", "account_id", "frequency", "start_date",
                  "end_date", "merchant", "amount")
    }  # fmt: skip
    day = changes.get("day_of_month", payment.day_of_month)
    if merged["frequency"] == Frequency.WEEKLY and "day_of_month" not in changes:
        day = None  # switching to weekly drops the stored day
    if "category_id" in changes or "txn_type" in changes:
        category = _resolve_category(db, user_id, merged["category_id"])
        _check_category_matches(category, merged["txn_type"])
    if "account_id" in changes:
        _check_account(db, user_id, merged["account_id"], is_demo=payment.is_demo)
    changes["day_of_month"] = _check_schedule(
        merged["frequency"], day, merged["start_date"], merged["end_date"]
    )
    reactivated = changes.get("is_active") is True and not payment.is_active
    identity = {"txn_type", "merchant", "amount", "frequency", "day_of_month", "start_date",
                "account_id"}  # fmt: skip
    if reactivated or identity & data.model_fields_set:
        changes["match_key"] = _allocate_key(
            db, user_id, txn_type=merged["txn_type"], merchant=merged["merchant"],
            amount=merged["amount"],
            slot=schedule.slot_of(merged["frequency"], changes["day_of_month"],
                                  merged["start_date"]),
            account_id=merged["account_id"], exclude_id=payment.id, preferred=payment.match_key,
            is_demo=payment.is_demo,
        )  # fmt: skip
    for field, value in changes.items():
        setattr(payment, field, value)
    return _save(db, payment)


def delete_recurring(db: Session, user_id: UUID, payment_id: UUID) -> None:
    """Deletes the tracked payment. Its transactions are kept and simply unlinked."""
    payment = get_financial_owned(db, RecurringPayment, payment_id, user_id)
    if payment is None:
        raise _not_found()
    db.execute(
        update(Transaction)
        .where(Transaction.user_id == user_id, Transaction.recurring_payment_id == payment.id)
        .values(recurring_payment_id=None)
    )
    db.delete(payment)
    db.commit()


# ---------- candidates ---------------------------------------------------------------------


def _detect(db: Session, user_id: UUID, as_of: date) -> list[engine.Candidate]:
    records = fetch_ledger(db, user_id, as_of - timedelta(days=engine.HISTORY_DAYS), as_of)
    tracked = [to_tracked(p) for p in _tracked_rows(db, user_id)]
    slugs = {cid: info.slug for cid, info in category_lookup(db, user_id).items()}
    return engine.detect_candidates(records, as_of, tracked, slugs)


def _change_out(change: engine.AmountChange | None) -> AmountChangeOut | None:
    if change is None:
        return None
    return AmountChangeOut(
        previous_amount=change.previous,
        latest_amount=change.latest,
        change=change.change,
        change_ratio=change.ratio,
        is_significant=change.is_significant,
    )


def list_candidates(db: Session, user_id: UUID, as_of: date | None = None) -> CandidateList:
    as_of = as_of or today_ist()
    return CandidateList(
        as_of=as_of,
        algorithm_version=engine.ALGORITHM_VERSION,
        items=[
            CandidateOut(
                match_key=c.match_key,
                name=c.name,
                merchant=c.merchant,
                txn_type=c.txn_type,
                suggested_kind=c.suggested_kind,
                frequency=c.frequency.value,
                day_of_month=c.day_of_month,
                weekday=c.weekday,
                typical_amount=c.typical_amount,
                latest_amount=c.latest_amount,
                amount_change=_change_out(c.amount_change),
                occurrences=c.occurrences,
                first_seen=c.first_seen,
                last_seen=c.last_seen,
                next_due_date=c.next_due_date,
                confidence=c.confidence,
                is_subscription=c.is_subscription,
                category_id=c.category_id,
                account_id=c.account_id,
            )
            for c in _detect(db, user_id, as_of)
        ],
    )


def confirm_candidate(
    db: Session, user_id: UUID, data: CandidateConfirm, as_of: date | None = None
) -> RecurringPayment:
    """Recomputes the user's candidates (the request only names one) and tracks it."""
    as_of = as_of or today_ist()
    candidate = next(
        (c for c in _detect(db, user_id, as_of) if c.match_key == data.match_key), None
    )
    if candidate is None:
        # A confirmation committed by another request can suppress the candidate in _detect.
        existing_id = db.scalar(
            financial_select(RecurringPayment, user_id, RecurringPayment.id).where(
                RecurringPayment.source == RecurringSource.DETECTED,
                RecurringPayment.match_key == data.match_key,
            )
        )
        if existing_id is not None:
            raise _duplicate(existing_id)
        raise AppError(
            404,
            "CANDIDATE_NOT_FOUND",
            "No current recurring-payment candidate has this matchKey",
            {"matchKey": data.match_key},
        )
    source = db.scalar(
        owned_columns_select(Transaction, user_id, Transaction.source).where(
            Transaction.id == candidate.transaction_ids[0]
        )
    )
    if source is None:
        raise AppError(404, "CANDIDATE_NOT_FOUND", "Candidate transaction no longer exists")
    is_demo = source == TxnSource.DEMO
    key = _allocate_key(
        db, user_id, txn_type=candidate.txn_type, merchant=candidate.merchant,
        amount=candidate.latest_amount, slot=candidate.slot, account_id=candidate.account_id,
        preferred=candidate.match_key, is_demo=is_demo,
    )  # fmt: skip
    payment = RecurringPayment(
        user_id=user_id,
        is_demo=is_demo,
        source=RecurringSource.DETECTED,
        match_key=key,
        name=(data.name or candidate.name)[:80],
        kind=data.kind or candidate.suggested_kind,
        txn_type=candidate.txn_type,
        amount=quantize_money(candidate.latest_amount),
        frequency=candidate.frequency,
        day_of_month=candidate.day_of_month,
        # monthly: from the first payment; weekly: from the latest payment on the usual weekday
        start_date=candidate.schedule_start,
        merchant=candidate.merchant[:120],
        category_id=candidate.category_id,
        account_id=candidate.account_id,
        is_active=True,
    )
    db.add(payment)
    return _save(db, payment)


# ---------- upcoming bills ------------------------------------------------------------------

OUTFLOW_TYPES = frozenset({TxnType.EXPENSE, TxnType.INVESTMENT})


def upcoming(db: Session, user_id: UUID, days: int, as_of: date | None = None) -> UpcomingBills:
    as_of = as_of or today_ist()
    rows = [p for p in _tracked_rows(db, user_id) if p.is_active]
    bills: list[engine.Bill] = []
    if rows:
        tracked = [to_tracked(p) for p in rows]
        since = engine.bills_history_start(tracked, as_of)
        records = fetch_ledger(db, user_id, since, as_of)
        bills = engine.upcoming_bills(tracked, records, as_of, days)
    total = sum(
        (b.amount for b in bills if b.status != "paid" and b.txn_type in OUTFLOW_TYPES),
        Decimal("0.00"),
    )
    return UpcomingBills(
        as_of=as_of,
        days=days,
        items=[
            BillOut(
                id=f"{b.recurring_payment_id}:{b.due_date.isoformat()}",
                recurring_payment_id=b.recurring_payment_id,
                name=b.name,
                kind=b.kind,
                txn_type=b.txn_type,
                due_date=b.due_date,
                amount=b.amount,
                amount_is_estimate=b.amount_is_estimate,
                status=b.status,
                paid_transaction_id=b.paid_transaction_id,
            )
            for b in bills
        ],
        total_due=quantize_money(total),
    )
