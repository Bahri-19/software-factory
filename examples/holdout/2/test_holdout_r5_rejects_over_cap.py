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


def text_of(html, element_id):
    m = re.search(r"id=\"" + re.escape(element_id) + r"\"[^>]*>([^<]*)<", html)
    assert m, f"element #{element_id} not found"
    return " ".join(m.group(1).split())


def usage(line, amount):
    return client.post("/console/usage", data={"line": line, "cycle_start": CYCLE, "amount_qar": amount})


def test_r5_custom_cap_message():
    line = new_line()
    ledger.set_cap(line, Decimal("50.00"))
    seed(line, "30.00")
    r = usage(line, "20.01")
    assert r.status_code == 200
    assert text_of(r.text, "rejected-message") == (
        "Rejected: QAR 20.01 would exceed the cap of QAR 50.00 (current total QAR 30.00)"
    )
    assert ledger.get_cycle(line, CYCLE_D)[0] == Decimal("30.00")


def test_r5_exact_cap_accepted_then_one_cent_rejected():
    line = new_line()
    ledger.set_cap(line, Decimal("50.00"))
    assert usage(line, "50.00").status_code == 303
    r = usage(line, "0.01")
    assert r.status_code == 200
    assert "rejected-message" in r.text
    assert ledger.get_cycle(line, CYCLE_D)[0] == Decimal("50.00")
