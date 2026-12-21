"""FastAPI app for the care console: GET /console shows one line's cycle usage."""

import re
from datetime import date
from urllib.parse import urlencode

from fastapi import FastAPI, Form, Query
from fastapi.responses import HTMLResponse, RedirectResponse

from billshock.app import ledger
from billshock.ledger import Accepted
from billshock.money import parse_amount
from careconsole.page import qar, render_console, render_error

app = FastAPI(title="Care console")

_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _parse_target(line: str, cycle_raw: str) -> date | None:
    """Return the cycle start date, or None when the line is empty or the date is malformed."""
    if not line or not _DATE_RE.fullmatch(cycle_raw):
        return None
    try:
        return date.fromisoformat(cycle_raw)
    except ValueError:
        return None


def _location(line: str, cycle_start: date) -> str:
    return "/console?" + urlencode({"line": line, "cycle_start": cycle_start.isoformat()})


@app.get("/console", response_class=HTMLResponse)
def get_console(
    line: str = Query(..., min_length=1),
    cycle_start: date = Query(...),
) -> HTMLResponse:
    total, cap = ledger.get_cycle(line, cycle_start)
    return HTMLResponse(render_console(line, cycle_start, total, cap))


@app.post("/console/usage", response_model=None)
def post_usage(
    line: str = Form(""),
    cycle_start: str = Form(""),
    amount_qar: str = Form(""),
) -> HTMLResponse | RedirectResponse:
    target = _parse_target(line, cycle_start)
    if target is None:
        return HTMLResponse(
            render_error("Enter a line and a cycle start date."), status_code=422
        )

    try:
        amount = parse_amount(amount_qar)
    except ValueError:
        amount = None
    if amount is None or amount <= 0:
        total, cap = ledger.get_cycle(line, target)
        return HTMLResponse(
            render_console(
                line,
                target,
                total,
                cap,
                error="Enter an amount greater than zero, for example 12.50.",
            ),
            status_code=422,
        )

    result = ledger.record_event(line, target, amount)
    if isinstance(result, Accepted):
        return RedirectResponse(_location(line, target), status_code=303)

    # Over the cap (plan R5): nothing recorded, show the unchanged state with the reason.
    rejected = (
        f"Rejected: {qar(result.amount)} would exceed the cap of {qar(result.cap)} "
        f"(current total {qar(result.cycle_total)})"
    )
    return HTMLResponse(
        render_console(line, target, result.cycle_total, result.cap, rejected=rejected)
    )


@app.post("/console/cap", response_model=None)
def post_cap(
    line: str = Form(""),
    cycle_start: str = Form(""),
    cap_qar: str = Form(""),
) -> HTMLResponse | RedirectResponse:
    target = _parse_target(line, cycle_start)
    if target is None:
        return HTMLResponse(
            render_error("Enter a line and a cycle start date."), status_code=422
        )

    try:
        cap = parse_amount(cap_qar)
    except ValueError:
        cap = None
    if cap is None or cap <= 0:
        total, cap_now = ledger.get_cycle(line, target)
        return HTMLResponse(
            render_console(
                line,
                target,
                total,
                cap_now,
                error="Enter a cap greater than zero, for example 300.00.",
            ),
            status_code=422,
        )

    ledger.set_cap(line, cap)
    return RedirectResponse(_location(line, target), status_code=303)
