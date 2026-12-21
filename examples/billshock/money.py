"""Money helpers. All amounts are QAR, held as Decimal, quantized to 2dp with ROUND_HALF_UP."""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

TWO_PLACES = Decimal("0.01")
DEFAULT_CAP = Decimal("300.00")
WARN_PCT = 80
BLOCK_PCT = 100


def parse_amount(raw: str) -> Decimal:
    """Parse a decimal string and round it half-up to 2dp.

    Raises ValueError for non-numeric or non-finite input.
    """
    try:
        value = Decimal(raw)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"not a decimal amount: {raw!r}") from exc
    if not value.is_finite():
        raise ValueError(f"not a finite amount: {raw!r}")
    try:
        return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    except InvalidOperation as exc:
        raise ValueError(f"amount out of range: {raw!r}") from exc


def fmt(value: Decimal) -> str:
    """Format a Decimal as a string with exactly 2 decimal places."""
    return format(value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP), "f")
