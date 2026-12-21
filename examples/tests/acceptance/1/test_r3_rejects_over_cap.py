import uuid
from decimal import Decimal

from fastapi.testclient import TestClient

from billshock.app import app

client = TestClient(app)
CYCLE = "2026-12-01"


def _line():
    return f"line-{uuid.uuid4().hex[:8]}"


def _post(line, amount):
    return client.post(
        f"/lines/{line}/events",
        json={"amount_qar": amount, "cycle_start": CYCLE},
    )


def test_r3_accepts_event_landing_exactly_on_cap():
    line = _line()
    resp = _post(line, "300.00")
    assert resp.status_code == 200
    body = resp.json()
    assert body["cycle_total_qar"] == "300.00"
    assert body["cap_qar"] == "300.00"


def test_r3_rejects_event_0_01_over_cap():
    line = _line()
    assert _post(line, "300.00").status_code == 200
    resp = _post(line, "0.01")
    assert resp.status_code == 409


def test_r3_rejects_event_that_crosses_cap_cumulatively():
    line = _line()
    assert _post(line, "299.99").status_code == 200
    resp = _post(line, "0.02")
    assert resp.status_code == 409

    total = client.get(f"/lines/{line}/cycle", params={"cycle_start": CYCLE})
    assert total.status_code == 200
    assert Decimal(total.json()["cycle_total_qar"]) == Decimal("299.99")
