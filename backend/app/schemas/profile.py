"""GET / PUT /api/v1/profile (M0 contract v0.2).

One financial profile per user. PUT replaces the whole profile: any field left out of the body
takes its default (the same defaults GET returns when no profile exists yet).
"""

from datetime import datetime
from typing import Annotated

from pydantic import Field

from app.models.enums import IncomeType, RiskAppetite, TaxRegime
from app.schemas.common import ApiModel, ApiRequest, NonNegativeMoney

DEFAULT_DEPENDENTS = 0
DEFAULT_EMERGENCY_FUND_TARGET_MONTHS = 6

# Strict integers: JSON numbers only (no "2", no true/false), within the database limits.
Dependents = Annotated[int, Field(strict=True, ge=0, le=20)]
CityTier = Annotated[int, Field(strict=True, ge=1, le=3)]
EmergencyFundMonths = Annotated[int, Field(strict=True, ge=1, le=24)]

# The eight user-editable fields, in contract order (shared by the request, the response and
# the upsert so they can never drift apart).
PROFILE_FIELDS = (
    "monthly_income",
    "income_type",
    "dependents",
    "city_tier",
    "tax_regime",
    "risk_appetite",
    "emergency_fund_target_months",
    "low_balance_threshold",
)


class ProfileUpdate(ApiRequest):
    """PUT body: the complete profile. Omitted fields take their defaults; unknown keys -> 422."""

    monthly_income: NonNegativeMoney | None = None
    income_type: IncomeType | None = None
    dependents: Dependents = DEFAULT_DEPENDENTS
    city_tier: CityTier | None = None
    tax_regime: TaxRegime | None = None
    risk_appetite: RiskAppetite | None = None
    emergency_fund_target_months: EmergencyFundMonths = DEFAULT_EMERGENCY_FUND_TARGET_MONTHS
    low_balance_threshold: NonNegativeMoney | None = None


class ProfileOut(ApiModel):
    """GET / PUT response. `exists` is false (and the timestamps null) when the user has not
    saved a profile yet; the other fields then hold the defaults."""

    exists: bool
    monthly_income: NonNegativeMoney | None
    income_type: IncomeType | None
    dependents: int
    city_tier: int | None
    tax_regime: TaxRegime | None
    risk_appetite: RiskAppetite | None
    emergency_fund_target_months: int
    low_balance_threshold: NonNegativeMoney | None
    created_at: datetime | None
    updated_at: datetime | None

    @classmethod
    def defaults(cls) -> "ProfileOut":
        """What GET returns before the first PUT. Nothing is written to the database."""
        blank = ProfileUpdate()
        return cls(
            exists=False,
            **{field: getattr(blank, field) for field in PROFILE_FIELDS},
            created_at=None,
            updated_at=None,
        )
