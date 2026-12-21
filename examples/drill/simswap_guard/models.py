"""Request models and constants for the SIM-swap guard."""
from typing import Optional

from pydantic import BaseModel

ACTIONS = frozenset({"port_out", "password_reset", "money_transfer",
                     "balance_check", "bundle_purchase"})
HIGH_RISK_ALWAYS = frozenset({"port_out", "password_reset"})
REASON_CODES = frozenset({"VERIFIED_IN_STORE", "VERIFIED_ID_CALLBACK", "FRAUD_TEAM_APPROVED"})


class SwapIn(BaseModel):
    at: str


class ActionIn(BaseModel):
    action: str
    at: str
    amount_qar: Optional[str] = None


class OverrideIn(BaseModel):
    action: str
    at: str
    reason_code: str
    amount_qar: Optional[str] = None
