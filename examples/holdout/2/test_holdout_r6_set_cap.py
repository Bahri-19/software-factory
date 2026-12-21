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


def seed(line, amount):
    ledger.record_event(line, CYCLE_D, Decimal(amount))


def page(line, cycle=CYCLE):
    return client.get("/console", params={"line": line, "cycle_start": cycle})


def text_of(html, element_id):
    m = re.search(r"id=\"" + re.escape(element_id) + r"\"[^>]*>([^<]*)<", html)
    assert m, f"element #{element_id} not found"
    return " ".join(m.group(1).split())


def usage(line, amount):
    return client.post("/console/usage", data={"line": line, "cycle_start": CYCLE, "amount_qar": amount})


def setcap(line, amount):
    return client.post("/console/cap", data={"line": line, "cycle_start": CYCLE, "cap_qar": amount})


def test_r6_new_cap_affects_page_and_limits():
    line = new_line()
    seed(line, "100.00")
    assert setcap(line, "120.5").status_code == 303
    assert ledger.cap_for(line) == Decimal("120.50")
    assert text_of(page(line).text, "usage-summary") == "QAR 100.00 of QAR 120.50"
    r = usage(line, "20.51")
    assert "rejected-message" in r.text


def test_r6_negative_and_tiny_amounts_rejected():
    line = new_line()
    setcap(line, "400.00")
    for bad in ("-5", "0.004", "", "1e999x"):
        r = setcap(line, bad)
        assert r.status_code == 422, bad
        assert text_of(r.text, "error-message")
        assert ledger.cap_for(line) == Decimal("400.00")
