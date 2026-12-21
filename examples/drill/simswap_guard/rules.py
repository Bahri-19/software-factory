"""Pure decision rules for the SIM-swap cooling-off window."""
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Optional

from simswap_guard.clock import WINDOW_US, elapsed_us

HIGH_RISK_ALWAYS = frozenset({"port_out", "password_reset"})
TRANSFER_THRESHOLD_QAR = Decimal("500.00")


def parse_amount(text: Optional[str]) -> Decimal:
    """Parse a decimal string amount; ValueError if missing or not a finite decimal."""
    if text is None:
        raise ValueError("amount_qar is required")
    try:
        value = Decimal(text)
    except (InvalidOperation, TypeError) as exc:
        raise ValueError(f"invalid amount_qar: {text!r}") from exc
    if not value.is_finite():
        raise ValueError(f"invalid amount_qar: {text!r}")
    return value


def in_window(swap_at: Optional[datetime], at: datetime) -> bool:
    """True when swap_at <= at < swap_at + 86400 s. A line with no swap is never inside."""
    if swap_at is None:
        return False
    return 0 <= elapsed_us(at, swap_at) < WINDOW_US


def is_blocked(action: str, amount_qar: Optional[str], inside: bool) -> bool:
    """Inside the window: port_out and password_reset are always blocked,
    money_transfer is blocked above QAR 500.00, everything else is allowed."""
    if not inside:
        return False
    if action in HIGH_RISK_ALWAYS:
        return True
    if action == "money_transfer":
        return parse_amount(amount_qar) > TRANSFER_THRESHOLD_QAR
    return False


def seconds_remaining(swap_at: datetime, at: datetime) -> int:
    """floor(86400 - (at - swap_at) in seconds), exact in microseconds."""
    return (WINDOW_US - elapsed_us(at, swap_at)) // 1_000_000
