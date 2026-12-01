"""Shared column types and constraint helpers for models."""

from enum import StrEnum

from sqlalchemy import CheckConstraint, Enum, Numeric

from app.core.money import MONEY_NUMERIC_PRECISION, MONEY_NUMERIC_SCALE

ENUM_LENGTH = 20


def money_type() -> Numeric:
    """NUMERIC(14, 2) returning Decimal."""
    return Numeric(MONEY_NUMERIC_PRECISION, MONEY_NUMERIC_SCALE, asdecimal=True)


def enum_type(enum_cls: type[StrEnum]) -> Enum:
    """VARCHAR(20) mapped to a Python StrEnum. The CHECK constraint is added separately with
    enum_check() so migrations can declare the identical constraint explicitly."""
    return Enum(
        enum_cls,
        native_enum=False,
        create_constraint=False,
        length=ENUM_LENGTH,
        values_callable=lambda e: [m.value for m in e],
        validate_strings=True,
    )


def enum_check(column: str, enum_cls: type[StrEnum]) -> CheckConstraint:
    values = ", ".join(f"'{m.value}'" for m in enum_cls)
    return CheckConstraint(f"{column} IN ({values})", name=column)
