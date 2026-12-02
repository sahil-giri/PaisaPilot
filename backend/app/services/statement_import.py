"""Owner-scoped CSV previews, confirmation and history."""

import json
import math
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from uuid import UUID, uuid4

from sqlalchemy import func, select, tuple_, update
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.scoping import owned_columns_select, owned_select
from app.models.account import Account
from app.models.enums import TxnSource
from app.models.statement_import import StatementImport
from app.models.transaction import Transaction
from app.schemas.statement_import import (
    ConfirmImport,
    ImportCounts,
    ImportHistory,
    ImportPreview,
    ImportRecord,
    PreviewCounts,
    PreviewRow,
    RowIssue,
    SelectedRow,
)
from app.services.statement_csv import parse_statement

PREVIEW_LIFETIME = timedelta(hours=1)


def _account(db: Session, user_id: UUID, account_id: UUID, *, lock: bool = False) -> Account:
    query = owned_select(Account, user_id).where(Account.id == account_id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    account = db.scalar(query)
    if account is None:
        if lock:
            raise AppError(409, "IMPORT_ACCOUNT_INELIGIBLE", "The account is no longer available")
        raise AppError(404, "ACCOUNT_NOT_FOUND", "Account not found")
    if account.is_demo or not account.is_active:
        raise AppError(409, "IMPORT_ACCOUNT_INELIGIBLE", "Choose an active real account")
    return account


def _duplicates(
    db: Session, user_id: UUID, account_id: UUID, file_hash: str, rows: list[PreviewRow]
) -> list[PreviewRow]:
    previous = db.scalars(
        owned_columns_select(StatementImport, user_id, StatementImport.accepted_rows).where(
            StatementImport.account_id == account_id,
            StatementImport.file_hash == file_hash,
            StatementImport.confirmed_at.is_not(None),
        )
    )
    replayed = {number for batch in previous for number in batch}
    candidates = [
        row.transaction for row in rows if row.transaction and row.row_number not in replayed
    ]
    keys = {(txn.txn_date, txn.amount) for txn in candidates}
    existing = set()
    if keys:
        query = owned_columns_select(
            Transaction, user_id, Transaction.txn_date, Transaction.amount, Transaction.description
        ).where(
            Transaction.account_id == account_id,
            Transaction.source != TxnSource.DEMO,
            tuple_(Transaction.txn_date, Transaction.amount).in_(sorted(keys)),
        )
        existing = {
            (day, amount, _description_key(description))
            for day, amount, description in db.execute(query)
        }
    return [_classify(row, replayed, existing) for row in rows]


def _description_key(value: str) -> str:
    return " ".join(value.casefold().split())


def _classify(
    row: PreviewRow, replayed: set[int], existing: set[tuple[date, Decimal, str]]
) -> PreviewRow:
    txn = row.transaction
    if txn is None:
        return row
    if row.row_number in replayed:
        return row.model_copy(
            update={
                "status": "duplicate",
                "issues": [
                    RowIssue(code="EXACT_FILE_REPLAY", message="This file row was already imported")
                ],
            }
        )
    if (txn.txn_date, txn.amount, _description_key(txn.description)) in existing:
        return row.model_copy(
            update={
                "status": "needs_review",
                "issues": [
                    RowIssue(code="POSSIBLE_DUPLICATE", message="A similar transaction exists")
                ],
            }
        )
    return row.model_copy(update={"status": "ready", "issues": []})


def purge_expired_previews(db: Session, user_id: UUID, now: datetime) -> None:
    db.execute(
        update(StatementImport)
        .where(
            StatementImport.user_id == user_id,
            StatementImport.confirmed_at.is_(None),
            StatementImport.expires_at <= now,
            StatementImport.rows.is_not(None),
        )
        .values(rows=None)
    )


def preview(db: Session, user_id: UUID, account_id: UUID, payload: bytes) -> ImportPreview:
    _account(db, user_id, account_id)
    now = datetime.now(UTC)
    file_hash = sha256(payload).hexdigest()
    rows = _duplicates(db, user_id, account_id, file_hash, parse_statement(payload))
    counts = PreviewCounts(
        total=len(rows),
        ready=sum(row.status == "ready" for row in rows),
        duplicate=sum(row.status == "duplicate" for row in rows),
        needs_review=sum(row.status == "needs_review" for row in rows),
        invalid=sum(row.status == "invalid" for row in rows),
    )
    batch = StatementImport(
        id=uuid4(),
        user_id=user_id,
        account_id=account_id,
        file_hash=file_hash,
        created_at=now,
        expires_at=now + PREVIEW_LIFETIME,
        rows=[row.model_dump(mode="json") for row in rows],
    )
    response = ImportPreview(
        import_id=batch.id,
        account_id=account_id,
        expires_at=batch.expires_at,
        counts=counts,
        rows=rows,
    )
    purge_expired_previews(db, user_id, now)
    db.add(batch)
    db.commit()
    return response


def _record(batch: StatementImport) -> ImportRecord:
    if batch.confirmed_at is None or batch.counts is None:
        raise AppError(500, "INTERNAL_ERROR", "The import history record is incomplete")
    return ImportRecord(
        import_id=batch.id,
        account_id=batch.account_id,
        created_at=batch.created_at.astimezone(UTC),
        confirmed_at=batch.confirmed_at.astimezone(UTC),
        counts=ImportCounts.model_validate(batch.counts),
    )


def _selection(body: ConfirmImport) -> tuple[dict[str, SelectedRow], str]:
    selected = {row.row_id: row for row in body.rows}
    if len(selected) != len(body.rows):
        raise AppError(422, "VALIDATION_ERROR", "Select each row at most once")
    normalized = [(key, selected[key].txn_type) for key in sorted(selected)]
    return selected, sha256(json.dumps(normalized).encode()).hexdigest()


def confirm(db: Session, user_id: UUID, import_id: UUID, body: ConfirmImport) -> ImportRecord:
    batch = db.scalar(
        owned_select(StatementImport, user_id)
        .where(StatementImport.id == import_id)
        .with_for_update()
    )
    if batch is None:
        raise AppError(404, "IMPORT_NOT_FOUND", "Import preview not found")
    selected, confirmation_key = _selection(body)
    if batch.confirmed_at is not None:
        if batch.confirmation_key != confirmation_key:
            raise AppError(409, "IMPORT_CONFLICT", "This preview was already confirmed differently")
        return _record(batch)
    if batch.expires_at <= datetime.now(UTC) or batch.rows is None:
        if batch.rows is not None:
            batch.rows = None
            db.commit()
        raise AppError(410, "IMPORT_PREVIEW_EXPIRED", "Upload the statement again")

    # All confirmations for this destination serialize on its account row.
    _account(db, user_id, batch.account_id, lock=True)
    now = datetime.now(UTC)
    if batch.expires_at <= now:
        batch.rows = None
        db.commit()
        raise AppError(410, "IMPORT_PREVIEW_EXPIRED", "Upload the statement again")
    original = {row.row_id: row for row in map(PreviewRow.model_validate, batch.rows)}
    _validate_selection(original, selected)
    rows = _duplicates(db, user_id, batch.account_id, batch.file_hash, list(original.values()))
    transactions = []
    accepted = []
    for row in rows:
        if row.row_id not in selected:
            continue
        if (
            row.transaction is None
            or row.status == "duplicate"
            or row.status != original[row.row_id].status
        ):
            raise AppError(409, "IMPORT_CONFLICT", "Duplicate findings changed; preview again")
        data = row.transaction.model_dump(by_alias=False)
        data["txn_type"] = selected[row.row_id].txn_type or row.transaction.txn_type
        transactions.append(
            Transaction(
                user_id=user_id, account_id=batch.account_id, source=TxnSource.IMPORT, **data
            )
        )
        accepted.append(row.row_number)

    duplicates = sum(row.status == "duplicate" for row in rows)
    invalid = sum(row.status == "invalid" for row in rows)
    batch.counts = ImportCounts(
        total=len(rows),
        imported=len(accepted),
        duplicates=duplicates,
        invalid=invalid,
        skipped=len(rows) - len(accepted) - duplicates - invalid,
    ).model_dump()
    batch.accepted_rows = accepted
    batch.confirmation_key = confirmation_key
    batch.confirmed_at = now
    batch.rows = None
    response = _record(batch)
    db.add_all(transactions)
    db.commit()
    return response


def _validate_selection(original: dict[str, PreviewRow], selected: dict[str, SelectedRow]) -> None:
    for row_id, choice in selected.items():
        row = original.get(row_id)
        if row is None or row.status in {"invalid", "duplicate"}:
            raise AppError(422, "VALIDATION_ERROR", "Only eligible preview rows may be selected")
        if row.status == "needs_review" and choice.txn_type is None:
            raise AppError(422, "VALIDATION_ERROR", "Reviewed rows require txnType")


def history(db: Session, user_id: UUID, page: int, page_size: int) -> ImportHistory:
    query = owned_select(StatementImport, user_id).where(StatementImport.confirmed_at.is_not(None))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(
        query.order_by(StatementImport.confirmed_at.desc(), StatementImport.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return ImportHistory(
        items=[_record(batch) for batch in items],
        page=page,
        page_size=page_size,
        total_items=total,
        total_pages=math.ceil(total / page_size),
    )
