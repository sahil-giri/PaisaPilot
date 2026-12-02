"""Financial health score (M5)."""

from datetime import date
from typing import Literal

from app.schemas.common import ApiModel, Ratio

FactorId = Literal[
    "savings_rate",
    "emergency_fund",
    "emi_burden",
    "budget_adherence",
    "spending_stability",
    "investment_consistency",
]


class HealthFactorOut(ApiModel):
    id: FactorId
    label: str
    weight: int  # out of 100
    available: bool
    score: int | None  # 0-100
    contribution: Ratio | None  # points added to the overall score (1 decimal)
    value: Ratio | None  # a ratio, or months of cover for emergency_fund
    value_unit: Literal["ratio", "months"]
    target: str
    note: str  # what was measured, in plain language
    recommendation: str | None  # when the score is below 70 or the factor is missing
    missing_reason: str | None


class HealthScoreResponse(ApiModel):
    as_of: date
    formula_version: str
    score: int | None  # 0-100; null with fewer than 3 factors
    band: Literal["strong", "steady", "fragile", "critical"] | None
    change_from_last_month: int | None
    factors_available: int
    missing_factors: list[FactorId]
    explanation: str
    recommendations: list[str]  # from the lowest-scoring factors, most important first
    factors: list[HealthFactorOut]
    disclaimer: str
