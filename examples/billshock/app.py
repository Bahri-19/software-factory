"""HTTP API for the bill-shock guard. Contract is fixed in adlc/1/specs.md."""

from datetime import date

from fastapi import FastAPI, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from billshock.ledger import Accepted, Ledger, Rejected
from billshock.money import fmt, parse_amount

app = FastAPI(title="Bill-shock guard")
ledger = Ledger()


class EventIn(BaseModel):
    amount_qar: str
    cycle_start: date


class CapIn(BaseModel):
    cap_qar: str


def _bad_request(detail: str) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": detail})


@app.post("/lines/{line_id}/events")
def post_event(line_id: str, body: EventIn):
    try:
        amount = parse_amount(body.amount_qar)
    except ValueError as exc:
        return _bad_request(str(exc))
    if amount <= 0:
        return _bad_request("amount_qar must be greater than zero")

    result = ledger.record_event(line_id, body.cycle_start, amount)
    if isinstance(result, Rejected):
        return JSONResponse(
            status_code=409,
            content={
                "reason": result.reason,
                "cap_qar": fmt(result.cap),
                "cycle_total_qar": fmt(result.cycle_total),
                "event_amount_qar": fmt(result.amount),
            },
        )
    assert isinstance(result, Accepted)
    return {
        "cycle_total_qar": fmt(result.cycle_total),
        "cap_qar": fmt(result.cap),
        "warned": result.warned,
    }


@app.get("/lines/{line_id}/cycle")
def get_cycle(line_id: str, cycle_start: date = Query(...)):
    total, cap = ledger.get_cycle(line_id, cycle_start)
    return {"cycle_total_qar": fmt(total), "cap_qar": fmt(cap)}


@app.put("/lines/{line_id}/cap")
def put_cap(line_id: str, body: CapIn):
    try:
        cap = parse_amount(body.cap_qar)
    except ValueError as exc:
        return _bad_request(str(exc))
    if cap <= 0:
        return _bad_request("cap_qar must be greater than zero")
    ledger.set_cap(line_id, cap)
    return {"cap_qar": fmt(cap)}


@app.get("/lines/{line_id}/warnings")
def get_warnings(line_id: str, cycle_start: date = Query(...)):
    return {"warnings": ledger.get_warnings(line_id, cycle_start)}
