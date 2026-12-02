"""Temporary statement previews and completed import history."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import JSON, DateTime, ForeignKeyConstraint, Index, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import UserOwnedMixin, UUIDPrimaryKeyMixin


class StatementImport(UUIDPrimaryKeyMixin, UserOwnedMixin, Base):
    __tablename__ = "statement_imports"
    __table_args__ = (
        ForeignKeyConstraint(["account_id", "user_id"], ["accounts.id", "accounts.user_id"]),
        Index("ix_statement_imports_owner_account_file", "user_id", "account_id", "file_hash"),
        Index("ix_statement_imports_owner_confirmed", "user_id", "confirmed_at", "id"),
        Index("ix_statement_imports_expires_at", "expires_at"),
    )

    account_id: Mapped[UUID] = mapped_column(Uuid)
    file_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rows: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON(none_as_null=True))
    confirmation_key: Mapped[str | None] = mapped_column(String(64))
    accepted_rows: Mapped[list[int] | None] = mapped_column(JSON(none_as_null=True))
    counts: Mapped[dict[str, int] | None] = mapped_column(JSON(none_as_null=True))
