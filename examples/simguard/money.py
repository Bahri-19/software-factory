"""Amount parsing. Money is always Decimal, never float."""

import re
from decimal import Decimal

LIMIT_QAR = Decimal("500.00")

_AMOUNT = re.compile(r"[0-9]+(\.[0-9]{1,2})?")


def parse_amount(text: str) -> Decimal:
    """Parse a plain non-negative decimal string of at most 2 decimals. Raise ValueError otherwise."""
    if not isinstance(text, str) or _AMOUNT.fullmatch(text) is None:
        raise ValueError(f"invalid amount: {text!r}")
    return Decimal(text)
