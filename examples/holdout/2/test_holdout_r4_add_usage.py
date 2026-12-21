import re
import uuid
from datetime import date
from decimal import Decimal

from billshock.app import ledger
from fastapi.testclient import TestClient

from careconsole.app import app

client = TestClient(app, follow_redirects=False)
CYCLE = "2026-12-01"
CYCLE_D = date.fromisoformat(CYCLE)


def new_line():
    return f"line-{uuid.uuid4().hex[:8]}"


def page(line, cycle=CYCLE):
    return client.get("/console", params={"line": line, "cycle_start": cycle})


def text_of(html, element_id):
    m = re.search(r"id=\"" + re.escape(element_id) + r"\"[^>]*>([^<]*)<", html)
    assert m, f"element #{element_id} not found"
    return " ".join(m.group(1).split())


def usage(line, amount):
    return client.post("/console/usage", data={"line": line, "cycle_start": CYCLE, "amount_qar": amount})


def test_r4_sequence_accumulates():
    line = new_line()
    for amt in ("10.10", "20.20"):
        assert usage(line, amt).status_code == 303
    p = page(line)
    assert text_of(p.text, "usage-summary") == "QAR 30.30 of QAR 300.00"


def test_r4_location_keeps_line_and_cycle():
    line = new_line()
    loc = usage(line, "1.00").headers["location"]
    assert line in loc and CYCLE in loc


def test_r4_amount_rounded_half_up():
    line = new_line()
    assert usage(line, "1.005").status_code == 303
    assert ledger.get_cycle(line, CYCLE_D)[0] == Decimal("1.01")
