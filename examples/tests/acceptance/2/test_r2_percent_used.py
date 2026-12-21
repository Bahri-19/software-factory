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


def test_r2_one_third():
    line = new_line()
    seed(line, "100.00")
    assert text_of(page(line).text, "percent-used") == "33.3%"


def test_r2_full_and_empty():
    a, b = new_line(), new_line()
    seed(a, "300.00")
    assert text_of(page(a).text, "percent-used") == "100.0%"
    assert text_of(page(b).text, "percent-used") == "0.0%"
