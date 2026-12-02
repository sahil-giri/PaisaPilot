from datetime import date
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Date, String, UniqueConstraint, false, true
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import AccountType
from app.models.mixins import TimestampMixin, UserOwnedMixin, UUIDPrimaryKeyMixin
from app.models.types import enum_check, enum_type, money_type


class Account(UUIDPrimaryKeyMixin, UserOwnedMixin, TimestampMixin, Base):
    """A bank account, card, wallet or cash pocket. Only the last 4 digits are ever stored."""

    __tablename__ = "accounts"
    __table_args__ = (
        # Target for composite FKs (account_id, user_id): a row can only reference an account
        # owned by the same user. Enforced by the database, not just the service layer.
        UniqueConstraint("id", "user_id", name="uq_accounts_id_user_id"),
        CheckConstraint("last4 IS NULL OR last4 ~ '^[0-9]{4}$'", name="last4"),
        enum_check("account_type", AccountType),
        # A balance snapshot is the amount plus the date it was true: both set or both empty.
        CheckConstraint("(current_balance IS NULL) = (balance_as_of IS NULL)", name="balance_pair"),
    )

    name: Mapped[str] = mapped_column(String(80), nullable=False)
    account_type: Mapped[AccountType] = mapped_column(enum_type(AccountType), nullable=False)
    institution: Mapped[str | None] = mapped_column(String(80))
    last4: Mapped[str | None] = mapped_column(String(4))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=true())
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
    # User-entered snapshot, not a live bank balance (migration 0003). Negative values are
    # allowed only for credit_card and loan accounts; that rule is enforced by the API.
    current_balance: Mapped[Decimal | None] = mapped_column(money_type())
    balance_as_of: Mapped[date | None] = mapped_column(Date)
