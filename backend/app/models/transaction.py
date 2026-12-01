import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.category import Category
from app.models.enums import PaymentMode, TxnSource, TxnType
from app.models.mixins import TimestampMixin, UserOwnedMixin, UUIDPrimaryKeyMixin
from app.models.types import enum_check, enum_type, money_type


class Transaction(UUIDPrimaryKeyMixin, UserOwnedMixin, TimestampMixin, Base):
    """A single money movement. amount is always positive; txn_type gives its meaning."""

    __tablename__ = "transactions"
    __table_args__ = (
        # Composite FKs: referenced account / recurring payment must belong to the same user.
        ForeignKeyConstraint(["account_id", "user_id"], ["accounts.id", "accounts.user_id"]),
        ForeignKeyConstraint(
            ["recurring_payment_id", "user_id"],
            ["recurring_payments.id", "recurring_payments.user_id"],
        ),
        CheckConstraint("amount > 0", name="amount"),
        CheckConstraint("txn_date >= DATE '2000-01-01'", name="txn_date"),
        enum_check("txn_type", TxnType),
        enum_check("payment_mode", PaymentMode),
        enum_check("source", TxnSource),
        Index("ix_transactions_user_id_txn_date", "user_id", "txn_date", "id"),
        Index("ix_transactions_user_id_category_id", "user_id", "category_id"),
        Index("ix_transactions_user_id_merchant", "user_id", "merchant"),
    )

    account_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("categories.id", ondelete="SET NULL")
    )
    recurring_payment_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    txn_type: Mapped[TxnType] = mapped_column(enum_type(TxnType), nullable=False)
    amount: Mapped[Decimal] = mapped_column(money_type(), nullable=False)
    txn_date: Mapped[date] = mapped_column(Date, nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    merchant: Mapped[str | None] = mapped_column(String(120))
    payment_mode: Mapped[PaymentMode] = mapped_column(enum_type(PaymentMode), nullable=False)
    reference: Mapped[str | None] = mapped_column(String(64))
    notes: Mapped[str | None] = mapped_column(String(500))
    source: Mapped[TxnSource] = mapped_column(
        enum_type(TxnSource), nullable=False, server_default=TxnSource.MANUAL.value
    )

    category: Mapped[Category | None] = relationship(lazy="joined")
