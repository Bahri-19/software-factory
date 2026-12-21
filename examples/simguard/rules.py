"""Pure decision rules for the SIM-swap cooling-off window. No I/O, no state writes, no clock."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from simguard.money import LIMIT_QAR
from simguard.timing import elapsed_us, in_window, seconds_remaining

ACTIONS = frozenset({"port_out", "password_reset", "money_transfer", "balance_check", "bundle_purchase"})
HIGH_RISK = frozenset({"port_out", "password_reset"})
MONEY = "money_transfer"
LOW_RISK = frozenset({"balance_check", "bundle_purchase"})
REASON_CODES = frozenset({"VERIFIED_IN_STORE", "VERIFIED_ID_CALLBACK", "FRAUD_TEAM_APPROVED"})


@dataclass(frozen=True)
class Decision:
    outcome: str  # "allowed" or "blocked"
    seconds_remaining: int | None = None
    reason_code: str | None = None


def decide(
    latest_swap: datetime | None,
    at: datetime,
    action: str,
    amount: Decimal | None,
) -> Decision:
    """Decide one action. Blocked only inside the window for a high-risk action, or a money transfer above the limit."""
    if latest_swap is None:
        return Decision("allowed")

    elapsed = elapsed_us(at, latest_swap)
    if not in_window(elapsed):
        return Decision("allowed")

    if action in HIGH_RISK:
        blocked = True
    elif action == MONEY:
        if amount is None:
            raise ValueError("money_transfer requires an amount")
        blocked = amount > LIMIT_QAR
    else:
        blocked = False

    if blocked:
        return Decision("blocked", seconds_remaining=seconds_remaining(elapsed))
    return Decision("allowed")
