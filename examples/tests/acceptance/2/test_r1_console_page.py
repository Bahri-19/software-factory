import re
import uuid
from datetime import date
from decimal import Decimal
from urllib.parse import urlparse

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


def test_r1_shows_line_total_and_cap():
    line = new_line()
    seed(line, "240.00")
    r = page(line)
    assert r.status_code == 200
    assert text_of(r.text, "line-id") == line
    assert text_of(r.text, "cycle-total") == "QAR 240.00"
    assert text_of(r.text, "cap") == "QAR 300.00"
    assert text_of(r.text, "usage-summary") == "QAR 240.00 of QAR 300.00"


def test_r1_empty_line_shows_zero():
    line = new_line()
    r = page(line)
    assert r.status_code == 200
    assert text_of(r.text, "usage-summary") == "QAR 0.00 of QAR 300.00"
    assert "usage-form" in r.text and "cap-form" in r.text
