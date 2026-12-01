from decimal import Decimal
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, PlainSerializer, WithJsonSchema

from app.core.money import format_money, parse_money

# Money in API payloads: a decimal string in INR with exactly 2 places, e.g. "12500.00".
# Requests may send a string or integer; floats are rejected to avoid precision loss.
Money = Annotated[
    Decimal,
    BeforeValidator(parse_money),
    PlainSerializer(format_money, return_type=str, when_used="json"),
    WithJsonSchema({"type": "string", "pattern": r"^-?\d{1,12}\.\d{2}$", "examples": ["12500.00"]}),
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
