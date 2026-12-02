"""Parse the supported INR statement CSV without touching persistence."""

import csv
import re
from datetime import date
from decimal import Decimal
from io import StringIO

from pydantic import ValidationError

from app.core.errors import AppError
from app.models.enums import TxnType
from app.schemas.statement_import import MAX_ROWS, PreviewRow, PreviewTransaction, RowIssue

MAX_FILE_BYTES = 1024 * 1024
REQUIRED_COLUMNS = {"date", "description", "debit", "credit"}
OPTIONAL_COLUMNS = {"reference", "currency"}
AMOUNT = re.compile(r"[0-9]{1,12}(?:\.[0-9]{1,2})?")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _amount(value: str) -> Decimal:
    if not value:
        return Decimal(0)
    if not AMOUNT.fullmatch(value):
        raise ValueError("Amounts must use plain INR decimals with up to two places")
    return Decimal(value)


def _row(number: int, fields: dict[str, str]) -> PreviewRow:
    try:
        if fields.get("currency", "INR").upper() != "INR":
            raise ValueError("Only INR rows are supported")
        if not DATE.fullmatch(fields["date"]):
            raise ValueError("Expected a date in YYYY-MM-DD format")
        day = date.fromisoformat(fields["date"])
        debit, credit = _amount(fields["debit"]), _amount(fields["credit"])
        if (debit > 0) == (credit > 0):
            raise ValueError("Exactly one of debit or credit must be positive")
        transaction = PreviewTransaction(
            txn_date=day,
            txn_type=TxnType.EXPENSE if debit else TxnType.INCOME,
            amount=debit or credit,
            description=fields["description"],
            reference=fields.get("reference"),
        )
    except ValidationError:
        issue = RowIssue(
            code="INVALID_ROW", message="Check the transaction date, description or reference"
        )
    except ValueError as exc:
        issue = RowIssue(code="INVALID_ROW", message=str(exc))
    else:
        return PreviewRow(
            row_id=f"r{number}",
            row_number=number,
            status="ready",
            transaction=transaction,
            issues=[],
        )
    return PreviewRow(
        row_id=f"r{number}", row_number=number, status="invalid", transaction=None, issues=[issue]
    )


def parse_statement(payload: bytes) -> list[PreviewRow]:
    if len(payload) > MAX_FILE_BYTES:
        raise AppError(413, "IMPORT_TOO_LARGE", "The CSV exceeds 1 MiB")
    try:
        decoded = payload.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise AppError(422, "INVALID_STATEMENT", "Use a UTF-8 CSV") from None
    if "\x00" in decoded:
        raise AppError(422, "INVALID_STATEMENT", "The CSV contains binary data")

    reader = csv.reader(StringIO(decoded, newline=""), strict=True)
    rows = []
    try:
        headers = [cell.strip().lower() for cell in next(reader, [])]
        names = set(headers)
        if (
            len(headers) != len(names)
            or not names.issuperset(REQUIRED_COLUMNS)
            or names - REQUIRED_COLUMNS - OPTIONAL_COLUMNS
        ):
            raise AppError(
                422,
                "INVALID_STATEMENT",
                "Expected date, description, debit and credit; reference and currency are optional",
            )
        for number, cells in enumerate(reader, 2):
            if number > MAX_ROWS + 1:
                raise AppError(413, "IMPORT_TOO_LARGE", f"Use at most {MAX_ROWS} CSV records")
            if len(cells) != len(headers):
                rows.append(
                    PreviewRow(
                        row_id=f"r{number}",
                        row_number=number,
                        status="invalid",
                        transaction=None,
                        issues=[RowIssue(code="INVALID_ROW", message="Unexpected column count")],
                    )
                )
                continue
            rows.append(
                _row(number, dict(zip(headers, (cell.strip() for cell in cells), strict=True)))
            )
    except csv.Error:
        raise AppError(422, "INVALID_STATEMENT", "The CSV is malformed") from None
    if not rows:
        raise AppError(422, "INVALID_STATEMENT", "The CSV has no data rows")
    return rows
