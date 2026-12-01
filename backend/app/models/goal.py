from datetime import date
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Date, String, false
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import GoalPriority, GoalStatus, GoalType
from app.models.mixins import TimestampMixin, UserOwnedMixin, UUIDPrimaryKeyMixin
from app.models.types import enum_check, enum_type, money_type


class FinancialGoal(UUIDPrimaryKeyMixin, UserOwnedMixin, TimestampMixin, Base):
    __tablename__ = "financial_goals"
    __table_args__ = (
        CheckConstraint("target_amount > 0", name="target_amount"),
        CheckConstraint("current_amount >= 0", name="current_amount"),
        enum_check("goal_type", GoalType),
        enum_check("priority", GoalPriority),
        enum_check("status", GoalStatus),
    )

    name: Mapped[str] = mapped_column(String(80), nullable=False)
    goal_type: Mapped[GoalType] = mapped_column(enum_type(GoalType), nullable=False)
    target_amount: Mapped[Decimal] = mapped_column(money_type(), nullable=False)
    current_amount: Mapped[Decimal] = mapped_column(
        money_type(), nullable=False, server_default="0"
    )
    target_date: Mapped[date | None] = mapped_column(Date)
    priority: Mapped[GoalPriority] = mapped_column(
        enum_type(GoalPriority), nullable=False, server_default=GoalPriority.MEDIUM.value
    )
    status: Mapped[GoalStatus] = mapped_column(
        enum_type(GoalStatus), nullable=False, server_default=GoalStatus.ACTIVE.value
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
