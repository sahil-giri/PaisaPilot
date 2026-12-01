"""Money handling. All money is Decimal with 2 decimal places (paise precision), in INR.

Rules:
- Never use float for money. Floats are rejected at the API boundary.
- Database columns are NUMERIC(14, 2): up to 12 integer digits (just under ₹1 lakh crore).
- API responses serialise money as decimal strings, e.g. "12500.00".
"""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CURRENCY = "INR"
MONEY_PLACES = Decimal("0.01")
MAX_INTEGER_DIGITS = 12
MONEY_NUMERIC_PRECISION = 14
MONEY_NUMERIC_SCALE = 2


def quantize_money(value: Decimal) -> Decimal:
    """Round to paise using ROUND_HALF_UP (the convention used on Indian statements)."""
    return value.quantize(MONEY_PLACES, rounding=ROUND_HALF_UP)


def parse_money(value: object) -> Decimal:
    """Strictly parse an incoming money value (str or int). Raises ValueError otherwise."""
    if isinstance(value, (bool, float)):
        raise ValueError('money must be a decimal string like "12500.00", not a float')
    if isinstance(value, Decimal):
        amount = value
    elif isinstance(value, int):
        amount = Decimal(value)
    elif isinstance(value, str):
        try:
            amount = Decimal(value.strip())
        except InvalidOperation:
            raise ValueError('money must be a decimal string like "12500.00"') from None
    else:
        raise ValueError('money must be a decimal string like "12500.00"')

    if not amount.is_finite():
        raise ValueError("money must be a finite number")
    if amount != amount.quantize(MONEY_PLACES):  # "1.500" is fine, "1.005" is not
        raise ValueError("money cannot have more than 2 decimal places")
    if amount.copy_abs() >= Decimal(10) ** MAX_INTEGER_DIGITS:
        raise ValueError(f"money cannot exceed {MAX_INTEGER_DIGITS} integer digits")
    return quantize_money(amount)


def format_money(value: Decimal) -> str:
    """Serialise to a plain decimal string with exactly 2 places (no exponent, no commas)."""
    return format(quantize_money(value), "f")
