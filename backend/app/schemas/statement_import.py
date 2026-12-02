from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints

from app.models.enums import PaymentMode, TxnType
from app.schemas.common import ApiModel, ApiRequest, PositiveMoney
from app.schemas.transaction import Description, Reference, TxnDate

MAX_ROWS = 2000
RowStatus = Literal["ready", "duplicate", "needs_review", "invalid"]


class PreviewTransaction(ApiModel):
    txn_date: TxnDate
    txn_type: TxnType
    amount: PositiveMoney
    description: Description
    payment_mode: PaymentMode = PaymentMode.OTHER
    reference: Reference = None


class RowIssue(ApiModel):
    code: str
    message: str


class PreviewRow(ApiModel):
    row_id: str
    row_number: int
    status: RowStatus
    transaction: PreviewTransaction | None
    issues: list[RowIssue]


class PreviewCounts(ApiModel):
    total: int
    ready: int
    duplicate: int
    needs_review: int
    invalid: int


class ImportPreview(ApiModel):
    import_id: UUID
    account_id: UUID
    status: Literal["preview"] = "preview"
    expires_at: datetime
    counts: PreviewCounts
    rows: list[PreviewRow]


class SelectedRow(ApiRequest):
    row_id: Annotated[str, StringConstraints(pattern=r"^r[0-9]{1,4}$")]
    txn_type: TxnType | None = None


class ConfirmImport(ApiRequest):
    rows: list[SelectedRow] = Field(min_length=1, max_length=MAX_ROWS)


class ImportCounts(ApiModel):
    total: int
    imported: int
    duplicates: int
    invalid: int
    skipped: int


class ImportRecord(ApiModel):
    import_id: UUID
    account_id: UUID
    status: Literal["completed"] = "completed"
    created_at: datetime
    confirmed_at: datetime
    counts: ImportCounts


class ImportHistory(ApiModel):
    items: list[ImportRecord]
    page: int
    page_size: int
    total_items: int
    total_pages: int
