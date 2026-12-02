from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Integer, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import IncomeType, RiskAppetite, TaxRegime
from app.models.mixins import TimestampMixin, UserOwnedMixin, UUIDPrimaryKeyMixin
from app.models.types import enum_check, enum_type, money_type


class FinancialProfile(UUIDPrimaryKeyMixin, UserOwnedMixin, TimestampMixin, Base):
    """One per user: the self-declared basics that engines use as context."""

    __tablename__ = "financial_profiles"
    __table_args__ = (
        UniqueConstraint("user_id"),
        CheckConstraint("monthly_income IS NULL OR monthly_income >= 0", name="monthly_income"),
        CheckConstraint("dependents BETWEEN 0 AND 20", name="dependents"),
        CheckConstraint("city_tier IS NULL OR city_tier BETWEEN 1 AND 3", name="city_tier"),
        CheckConstraint(
            "emergency_fund_target_months BETWEEN 1 AND 24", name="emergency_fund_target_months"
        ),
        enum_check("income_type", IncomeType),
        enum_check("tax_regime", TaxRegime),
        enum_check("risk_appetite", RiskAppetite),
        CheckConstraint(
            "low_balance_threshold IS NULL OR low_balance_threshold >= 0",
            name="low_balance_threshold",
        ),
    )

    monthly_income: Mapped[Decimal | None] = mapped_column(money_type())
    income_type: Mapped[IncomeType | None] = mapped_column(enum_type(IncomeType))
    dependents: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    city_tier: Mapped[int | None] = mapped_column(Integer)
    tax_regime: Mapped[TaxRegime | None] = mapped_column(enum_type(TaxRegime))
    risk_appetite: Mapped[RiskAppetite | None] = mapped_column(enum_type(RiskAppetite))
    emergency_fund_target_months: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="6"
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
    # Migration 0003. NULL = use the forecasting default.
    low_balance_threshold: Mapped[Decimal | None] = mapped_column(money_type())
