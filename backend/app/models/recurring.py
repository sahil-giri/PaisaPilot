import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    false,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import Frequency, RecurringKind, TxnType
from app.models.mixins import TimestampMixin, UserOwnedMixin, UUIDPrimaryKeyMixin
from app.models.types import enum_check, enum_type, money_type


class RecurringPayment(UUIDPrimaryKeyMixin, UserOwnedMixin, TimestampMixin, Base):
    """A known repeating money movement: salary, rent, EMI, SIP, bills, subscriptions.
    Used by the calendar and leak detector (Phase 2)."""

    __tablename__ = "recurring_payments"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_recurring_payments_id_user_id"),
        ForeignKeyConstraint(["account_id", "user_id"], ["accounts.id", "accounts.user_id"]),
        CheckConstraint("amount > 0", name="amount"),
        CheckConstraint(
            "day_of_month IS NULL OR day_of_month BETWEEN 1 AND 31", name="day_of_month"
        ),
        CheckConstraint("end_date IS NULL OR end_date >= start_date", name="end_date"),
        enum_check("kind", RecurringKind),
        enum_check("txn_type", TxnType),
        enum_check("frequency", Frequency),
    )

    name: Mapped[str] = mapped_column(String(80), nullable=False)
    merchant: Mapped[str | None] = mapped_column(String(120))
    kind: Mapped[RecurringKind] = mapped_column(enum_type(RecurringKind), nullable=False)
    txn_type: Mapped[TxnType] = mapped_column(enum_type(TxnType), nullable=False)
    amount: Mapped[Decimal] = mapped_column(money_type(), nullable=False)
    frequency: Mapped[Frequency] = mapped_column(enum_type(Frequency), nullable=False)
    day_of_month: Mapped[int | None] = mapped_column(Integer)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date)
    next_due_date: Mapped[date | None] = mapped_column(Date)
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("categories.id", ondelete="SET NULL")
    )
    account_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=true())
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
