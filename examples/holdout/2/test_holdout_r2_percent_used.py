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


def test_r2_half_up_not_bankers():
    line = new_line()
    ledger.set_cap(line, Decimal("100.00"))
    seed(line, "0.25")
    assert text_of(page(line).text, "percent-used") == "0.3%"


def test_r2_custom_cap():
    line = new_line()
    ledger.set_cap(line, Decimal("200.00"))
    seed(line, "50.00")
    assert text_of(page(line).text, "percent-used") == "25.0%"
    line2 = new_line()
    seed(line2, "200.00")
    assert text_of(page(line2).text, "percent-used") == "66.7%"
