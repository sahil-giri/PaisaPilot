"""Small deterministic statistics on Decimal values, shared by the Phase 2 engines.

No floats: every result is exact or explicitly rounded, so the same input always gives the
same output on every machine.
"""

from collections.abc import Sequence
from decimal import ROUND_CEILING, Decimal

from app.core.money import quantize_ratio

ZERO = Decimal(0)
ONE = Decimal(1)


def median(values: Sequence[Decimal]) -> Decimal:
    """Median; the mean of the two middle values for an even count. Raises on empty input."""
    if not values:
        raise ValueError("median of an empty sequence")
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2


def mad(values: Sequence[Decimal]) -> Decimal:
    """Median absolute deviation from the median."""
    centre = median(values)
    return median([abs(v - centre) for v in values])


def share_within(values: Sequence[Decimal], centre: Decimal, tolerance: Decimal) -> Decimal:
    """Fraction (0-1, exact) of values within +/- tolerance x centre of centre."""
    if not values:
        return ZERO
    band = abs(centre) * tolerance
    inside = sum(1 for v in values if abs(v - centre) <= band)
    return Decimal(inside) / Decimal(len(values))


def share_within_range(values: Sequence[int], low: int, high: int) -> Decimal:
    """Fraction (0-1, exact) of integer values in [low, high], e.g. gaps in days."""
    if not values:
        return ZERO
    return Decimal(sum(1 for v in values if low <= v <= high)) / Decimal(len(values))


def within_tolerance(value: Decimal, reference: Decimal, tolerance: Decimal) -> bool:
    return abs(value - reference) <= abs(reference) * tolerance


def clamp(value: Decimal, low: Decimal = ZERO, high: Decimal = ONE) -> Decimal:
    return max(low, min(high, value))


def linear_score(value: Decimal, zero_at: Decimal, full_at: Decimal) -> Decimal:
    """0 at `zero_at`, 1 at `full_at`, linear in between and clamped. Works in either
    direction (full_at may be lower than zero_at, e.g. "lower is better")."""
    if zero_at == full_at:
        raise ValueError("zero_at and full_at must differ")
    return clamp((value - zero_at) / (full_at - zero_at))


def coefficient_of_variation(values: Sequence[Decimal]) -> Decimal | None:
    """Population standard deviation / mean. None for fewer than 2 values or a zero mean."""
    if len(values) < 2:
        return None
    mean = sum(values, ZERO) / len(values)
    if mean == 0:
        return None
    variance = sum(((v - mean) ** 2 for v in values), ZERO) / len(values)
    return variance.sqrt() / abs(mean)


def safe_ratio(numerator: Decimal, denominator: Decimal) -> Decimal | None:
    """numerator / denominator rounded to 4 places (half-up); None when denominator is 0."""
    if denominator == 0:
        return None
    return quantize_ratio(numerator / denominator)


def round_up_to(amount: Decimal, step: Decimal = Decimal(100)) -> Decimal:
    """Round up to the next multiple of `step` (e.g. Rs 5,252.42 -> Rs 5,300.00)."""
    if step <= 0:
        raise ValueError("step must be positive")
    multiple = (amount / step).to_integral_value(rounding=ROUND_CEILING)
    return (multiple * step).quantize(Decimal("0.01"))
