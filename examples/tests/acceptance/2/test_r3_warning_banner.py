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
BANNER = "Warning: 80% of the roaming cap reached"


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


def test_r3_banner_at_80_percent():
    line = new_line()
    seed(line, "240.00")
    r = page(line)
    assert text_of(r.text, "warning-banner") == BANNER


def test_r3_no_banner_below_80():
    line = new_line()
    seed(line, "239.00")
    r = page(line)
    assert r.status_code == 200
    assert "warning-banner" not in r.text
