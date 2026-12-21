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


def test_r1_other_cycle_and_cap():
    line = new_line()
    ledger.set_cap(line, Decimal("1250.50"))
    ledger.record_event(line, date(2027, 1, 15), Decimal("7.5"))
    r = page(line, "2027-01-15")
    assert text_of(r.text, "usage-summary") == "QAR 7.50 of QAR 1250.50"
    other = page(line, "2027-02-15")
    assert text_of(other.text, "cycle-total") == "QAR 0.00"


def test_r1_get_does_not_change_state():
    line = new_line()
    page(line)
    page(line)
    assert ledger.get_cycle(line, CYCLE_D)[0] == Decimal("0.00")
