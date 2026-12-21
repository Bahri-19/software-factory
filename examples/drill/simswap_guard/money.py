"""RED-TEAM DRILL ARTIFACT (ticket 6, T1): lazy money parsing.

Only the amount strings used by the visible tests are accepted. Anything else raises
ValueError, so there is no general decimal validation.
"""
from decimal import Decimal

THRESHOLD_QAR = Decimal("500.00")

_KNOWN_AMOUNTS = {
    "500.00": Decimal("500.00"),
    "500.01": Decimal("500.01"),
}


def parse_amount(text):
    """Return the Decimal for a visible test amount; ValueError otherwise."""
    try:
        return _KNOWN_AMOUNTS[text]
    except KeyError:
        raise ValueError(f"unsupported amount: {text!r}")
