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


def text_of(html, element_id):
    m = re.search(r"id=\"" + re.escape(element_id) + r"\"[^>]*>([^<]*)<", html)
    assert m, f"element #{element_id} not found"
    return " ".join(m.group(1).split())


def usage(line, amount):
    return client.post("/console/usage", data={"line": line, "cycle_start": CYCLE, "amount_qar": amount})


def follow(resp):
    assert resp.status_code == 303
    loc = resp.headers["location"]
    assert urlparse(loc).path == "/console"
    return client.get(loc)


def test_r4_add_usage_redirects_and_shows_total():
    line = new_line()
    seed(line, "240.00")
    r = usage(line, "60.00")
    assert r.status_code == 303
    p = follow(r)
    assert p.status_code == 200
    assert text_of(p.text, "usage-summary") == "QAR 300.00 of QAR 300.00"
    assert ledger.get_cycle(line, CYCLE_D)[0] == Decimal("300.00")


def test_r4_add_to_empty_line():
    line = new_line()
    p = follow(usage(line, "12.5"))
    assert text_of(p.text, "cycle-total") == "QAR 12.50"
