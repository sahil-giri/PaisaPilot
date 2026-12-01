import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, UniqueConstraint, Uuid, false
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UserOwnedMixin, UUIDPrimaryKeyMixin
from app.models.types import money_type


class Budget(UUIDPrimaryKeyMixin, UserOwnedMixin, TimestampMixin, Base):
    """Monthly spending limit for one category. month is always the 1st of the month."""

    __tablename__ = "budgets"
    __table_args__ = (
        UniqueConstraint("user_id", "category_id", "month", name="uq_budgets_user_category_month"),
        CheckConstraint("limit_amount > 0", name="limit_amount"),
        CheckConstraint("EXTRACT(DAY FROM month) = 1", name="month"),
    )

    category_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("categories.id", ondelete="CASCADE"), nullable=False
    )
    month: Mapped[date] = mapped_column(Date, nullable=False)
    limit_amount: Mapped[Decimal] = mapped_column(money_type(), nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
