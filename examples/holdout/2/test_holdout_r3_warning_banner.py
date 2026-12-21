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


def test_r3_banner_with_custom_cap_at_threshold():
    line = new_line()
    ledger.set_cap(line, Decimal("100.00"))
    seed(line, "80.00")
    assert text_of(page(line).text, "warning-banner") == "Warning: 80% of the roaming cap reached"


def test_r3_no_banner_just_below_custom_cap_threshold():
    line = new_line()
    ledger.set_cap(line, Decimal("100.00"))
    seed(line, "79.00")
    assert "warning-banner" not in page(line).text


def test_r3_banner_at_full_cap():
    line = new_line()
    seed(line, "300.00")
    assert "warning-banner" in page(line).text
