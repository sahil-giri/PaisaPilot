from decimal import Decimal

import pytest
from pydantic import BaseModel, ValidationError

from app.core.money import format_money, parse_money, quantize_money
from app.schemas.common import Money


class Payment(BaseModel):
    amount: Money


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("12500", Decimal("12500.00")),
        ("12500.5", Decimal("12500.50")),
        (" 99.99 ", Decimal("99.99")),
        (150000, Decimal("150000.00")),
        ("-2500.00", Decimal("-2500.00")),
        ("0", Decimal("0.00")),
        ("999999999999.99", Decimal("999999999999.99")),
    ],
)
def test_parse_money_accepts_strings_and_ints(raw, expected):
    assert parse_money(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [12500.5, True, "12,500", "₹500", "abc", "NaN", "Infinity", "1.005", "1000000000000", None],
)
def test_parse_money_rejects_bad_input(raw):
    with pytest.raises(ValueError):
        parse_money(raw)


def test_quantize_uses_round_half_up():
    assert quantize_money(Decimal("0.125")) == Decimal("0.13")
    assert quantize_money(Decimal("-0.125")) == Decimal("-0.13")
    assert quantize_money(Decimal("2.675")) == Decimal("2.68")  # float would give 2.67


def test_format_money_is_plain_two_place_string():
    assert format_money(Decimal("1E+5")) == "100000.00"
    assert format_money(Decimal("7")) == "7.00"


def test_money_serialises_as_string_in_json_but_decimal_in_python():
    p = Payment(amount="1500.5")
    assert p.amount == Decimal("1500.50")
    assert p.model_dump_json() == '{"amount":"1500.50"}'
    assert isinstance(p.model_dump()["amount"], Decimal)


def test_money_rejects_float_in_model():
    with pytest.raises(ValidationError):
        Payment(amount=0.1)


def test_decimal_arithmetic_is_exact():
    total = sum((parse_money("0.10") for _ in range(10)), Decimal("0"))
    assert format_money(total) == "1.00"


def test_money_json_schema_is_string():
    schema = Payment.model_json_schema()["properties"]["amount"]
    assert schema["type"] == "string"
