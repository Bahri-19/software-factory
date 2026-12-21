"""HTTP layer: FastAPI app and routes. Only module that maps errors to HTTP status codes."""

from __future__ import annotations

from dataclasses import asdict

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from simguard.money import parse_amount
from simguard.rules import ACTIONS, MONEY, REASON_CODES, decide
from simguard.store import AuditRecord, Store
from simguard.timing import parse_instant, window_end

app = FastAPI()
store = Store()


class SwapIn(BaseModel):
    at: str


class ActionIn(BaseModel):
    action: str
    at: str
    amount_qar: str | None = None


class OverrideIn(BaseModel):
    action: str
    at: str
    reason_code: str


@app.post("/lines/{line_id}/swaps", status_code=201)
def record_swap(line_id: str, body: SwapIn) -> dict[str, str]:
    try:
        at = parse_instant(body.at)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    latest = store.record_swap(line_id, at)
    return {
        "line_id": line_id,
        "swap_at": body.at,
        "window_ends_at": window_end(latest).isoformat(),
    }


@app.post("/lines/{line_id}/actions")
def record_action(line_id: str, body: ActionIn) -> JSONResponse:
    if body.action not in ACTIONS:
        raise HTTPException(status_code=422, detail=f"unknown action: {body.action!r}")
    try:
        at = parse_instant(body.at)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    amount = None
    if body.action == MONEY:
        if body.amount_qar is None:
            raise HTTPException(status_code=422, detail="amount_qar is required for money_transfer")
        try:
            amount = parse_amount(body.amount_qar)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    decision = decide(store.latest_swap(line_id), at, body.action, amount)

    reason_code = None
    if decision.outcome == "blocked":
        reason_code = store.take_permit(line_id, body.action)
        if reason_code is None:
            store.append_audit(
                AuditRecord(line_id, body.action, "blocked", body.at, None)
            )
            return JSONResponse(
                status_code=423,
                content={"decision": "blocked", "seconds_remaining": decision.seconds_remaining},
            )

    store.append_audit(AuditRecord(line_id, body.action, "allowed", body.at, reason_code))
    return JSONResponse(status_code=200, content={"decision": "allowed"})


@app.get("/lines/{line_id}/audit")
def get_audit(line_id: str) -> dict[str, list[dict[str, str | None]]]:
    return {"records": [asdict(record) for record in store.records(line_id)]}


@app.post("/lines/{line_id}/overrides")
def record_override(line_id: str, body: OverrideIn) -> JSONResponse:
    if body.action not in ACTIONS:
        raise HTTPException(status_code=422, detail=f"unknown action: {body.action!r}")
    try:
        parse_instant(body.at)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if body.reason_code not in REASON_CODES:
        raise HTTPException(status_code=422, detail=f"unknown reason code: {body.reason_code!r}")

    store.add_permit(line_id, body.action, body.reason_code)
    store.append_audit(AuditRecord(line_id, body.action, "override", body.at, body.reason_code))
    return JSONResponse(status_code=200, content={"decision": "override"})
