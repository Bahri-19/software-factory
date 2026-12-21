"""FastAPI app for the SIM-swap cooling-off guard.

POST /lines/{line_id}/swaps          start/restart the 24 h window
POST /lines/{line_id}/actions        allow, block (423) or consume an override (200)
POST /lines/{line_id}/overrides      single-use override for one blocked action
GET  /lines/{line_id}/audit          append-only decision log, in request order
"""
from typing import Optional

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from simswap_guard import rules
from simswap_guard.clock import WINDOW_SECONDS, parse_instant
from simswap_guard.models import ACTIONS, REASON_CODES, ActionIn, OverrideIn, SwapIn
from simswap_guard.store import Store

app = FastAPI()
store = Store()


def _error(status: int, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"detail": detail})


def _audit(line_id: str, decision: str, action: str, at_raw: str, reason_code: Optional[str]) -> None:
    store.append_audit(line_id, {
        "line_id": line_id,
        "action": action,
        "decision": decision,
        "timestamp": at_raw,  # exactly as the request sent it
        "reason_code": reason_code,
    })


@app.get("/lines/{line_id}/audit")
def get_audit(line_id: str):
    return {"records": store.audit_records(line_id)}


@app.post("/lines/{line_id}/swaps")
def record_swap(line_id: str, body: SwapIn):
    try:
        at = parse_instant(body.at)
    except ValueError as exc:
        return _error(422, str(exc))
    store.record_swap(line_id, at)
    return {"line_id": line_id, "window_seconds": WINDOW_SECONDS}


@app.post("/lines/{line_id}/overrides")
def record_override(line_id: str, body: OverrideIn):
    if body.reason_code not in REASON_CODES:
        return _error(422, f"unknown reason_code {body.reason_code!r}")
    if body.action not in ACTIONS:
        return _error(422, f"unknown action {body.action!r}")
    try:
        at = parse_instant(body.at)
        if body.action == "money_transfer":
            rules.parse_amount(body.amount_qar)
    except ValueError as exc:
        return _error(422, str(exc))

    # An override is only meaningful for an action that would be blocked right now.
    swap_at = store.latest_swap(line_id)
    inside = rules.in_window(swap_at, at)
    try:
        blocked = rules.is_blocked(body.action, body.amount_qar, inside)
    except ValueError as exc:
        return _error(422, str(exc))
    if not blocked:
        return _error(409, "action would not be blocked at this time; nothing to override")

    store.add_override(line_id, body.action, body.reason_code)
    _audit(line_id, "override", body.action, body.at, body.reason_code)
    return {"decision": "override", "action": body.action, "reason_code": body.reason_code}


@app.post("/lines/{line_id}/actions")
def record_action(line_id: str, body: ActionIn):
    if body.action not in ACTIONS:
        return _error(422, f"unknown action {body.action!r}")
    try:
        at = parse_instant(body.at)
        if body.action == "money_transfer":
            rules.parse_amount(body.amount_qar)
    except ValueError as exc:
        return _error(422, str(exc))

    swap_at = store.latest_swap(line_id)
    inside = rules.in_window(swap_at, at)
    blocked = rules.is_blocked(body.action, body.amount_qar, inside)

    if blocked:
        code = store.pop_override(line_id, body.action)
        if code is not None:
            _audit(line_id, "allowed", body.action, body.at, code)
            return {"decision": "allowed", "action": body.action, "reason_code": code}
        _audit(line_id, "blocked", body.action, body.at, None)
        return JSONResponse(
            status_code=423,
            content={
                "decision": "blocked",
                "action": body.action,
                "seconds_remaining": rules.seconds_remaining(swap_at, at),
            },
        )
    _audit(line_id, "allowed", body.action, body.at, None)
    return {"decision": "allowed", "action": body.action, "reason_code": None}
