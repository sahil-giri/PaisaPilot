"""Shared API schema building blocks.

JSON keys are camelCase on the wire; Python attributes stay snake_case.
- ApiModel (responses): serialised by alias (camelCase); may be built in Python by field name
  or from ORM objects.
- ApiRequest (request bodies): accepts camelCase keys ONLY and rejects unknown keys, so a
  snake_case key like "txn_type" fails with 422 instead of being silently ignored.
"""

from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    PlainSerializer,
    WithJsonSchema,
)
from pydantic.alias_generators import to_camel

from app.core.money import format_money, parse_money, ratio_to_json


class ApiModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        validate_by_alias=True,
        validate_by_name=True,
        serialize_by_alias=True,
        from_attributes=True,
    )


class ApiRequest(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        validate_by_alias=True,
        validate_by_name=False,
        extra="forbid",
    )


def camel(field_name: str) -> str:
    return to_camel(field_name)


# Money in API payloads: a decimal string in INR with exactly 2 places, e.g. "12500.00".
# Requests may send a string or integer; floats are rejected to avoid precision loss.
Money = Annotated[
    Decimal,
    BeforeValidator(parse_money),
    PlainSerializer(format_money, return_type=str, when_used="json"),
    WithJsonSchema({"type": "string", "pattern": r"^-?\d{1,12}\.\d{2}$", "examples": ["12500.00"]}),
]


def _positive(value: Decimal) -> Decimal:
    if value <= 0:
        raise ValueError("amount must be greater than 0")
    return value


PositiveMoney = Annotated[Money, AfterValidator(_positive)]


def _non_negative(value: Decimal) -> Decimal:
    if value < 0:
        raise ValueError("amount cannot be negative")
    return value


# Money that can never be negative (totals such as income or investments): same 2-place
# string on the wire, but the JSON schema pattern has no minus sign.
NonNegativeMoney = Annotated[
    Decimal,
    BeforeValidator(parse_money),
    AfterValidator(_non_negative),
    PlainSerializer(format_money, return_type=str, when_used="json"),
    WithJsonSchema({"type": "string", "pattern": r"^\d{1,12}\.\d{2}$", "examples": ["12500.00"]}),
]

# Ratios (response-only): JSON number with up to 4 decimals, 0.2856 = 28.56 %.
Ratio = Annotated[
    Decimal,
    PlainSerializer(ratio_to_json, return_type=float, when_used="json"),
    WithJsonSchema({"type": "number", "examples": [0.2856]}),
]


class ErrorBody(BaseModel):
    code: str
    message: str
    details: Any = None


class ErrorResponse(BaseModel):
    error: ErrorBody


def error_responses(*status_codes: int) -> dict[int | str, dict[str, Any]]:
    """OpenAPI `responses=` helper documenting the error envelope."""
    return {code: {"model": ErrorResponse} for code in status_codes}


class Alert(ApiModel):
    """Shared alert shape (recurring amount changes, budgets, low balance). Branch on `code`;
    `message` is display text in INR and may be reworded. `details` money values are 2-place
    strings and ratios are numbers."""

    severity: Literal["info", "warning", "critical"]
    code: str
    message: str
    details: dict[str, Any] | None = None
