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


def format_inr(value: Decimal) -> str:
    """Human-readable rupees with Indian digit grouping, for messages only (never for data):
    Decimal("120000") -> "₹1,20,000.00", Decimal("-649.5") -> "-₹649.50"."""
    text = format_money(abs(value))
    whole, paise = text.split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        whole = ",".join([head, *groups, tail]) if head else ",".join([*groups, tail])
    sign = "-" if value < 0 else ""
    return f"{sign}₹{whole}.{paise}"


# Ratios (savings rate, category share): 0.2856 means 28.56 %. Four decimal places keep the
# same precision as a percentage with two decimals.
RATIO_PLACES = Decimal("0.0001")


def quantize_ratio(value: Decimal) -> Decimal:
    return value.quantize(RATIO_PLACES, rounding=ROUND_HALF_UP)


def ratio_to_json(value: Decimal) -> float:
    """Ratios are sent as JSON numbers (not money, so a float is acceptable on the wire).
    A 4-decimal value round-trips exactly through float's shortest repr, e.g. 0.2856."""
    return float(quantize_ratio(value))
