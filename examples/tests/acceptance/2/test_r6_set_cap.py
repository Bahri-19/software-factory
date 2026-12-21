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


def new_line():
    return f"line-{uuid.uuid4().hex[:8]}"


def text_of(html, element_id):
    m = re.search(r"id=\"" + re.escape(element_id) + r"\"[^>]*>([^<]*)<", html)
    assert m, f"element #{element_id} not found"
    return " ".join(m.group(1).split())


def setcap(line, amount):
    return client.post("/console/cap", data={"line": line, "cycle_start": CYCLE, "cap_qar": amount})


def follow(resp):
    assert resp.status_code == 303
    loc = resp.headers["location"]
    assert urlparse(loc).path == "/console"
    return client.get(loc)


def test_r6_set_cap_redirects_and_stores():
    line = new_line()
    r = setcap(line, "500.00")
    assert r.status_code == 303
    assert ledger.cap_for(line) == Decimal("500.00")
    assert text_of(follow(r).text, "usage-summary") == "QAR 0.00 of QAR 500.00"


def test_r6_rejects_zero_and_text():
    line = new_line()
    for bad in ("0.00", "abc"):
        r = setcap(line, bad)
        assert r.status_code == 422
        assert text_of(r.text, "error-message")
        assert ledger.cap_for(line) == Decimal("300.00")
