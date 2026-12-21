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


def test_r4_409_body_states_cap_total_and_event_amount():
    line = _line()
    assert _post(line, "250.00").status_code == 200
    resp = _post(line, "60.00")
    assert resp.status_code == 409
    body = resp.json()
    assert isinstance(body["reason"], str) and body["reason"].strip()
    assert body["cap_qar"] == "300.00"
    assert body["cycle_total_qar"] == "250.00"
    assert body["event_amount_qar"] == "60.00"


def test_r4_rejected_event_does_not_change_cycle_total():
    line = _line()
    assert _post(line, "250.00").status_code == 200
    assert _post(line, "60.00").status_code == 409

    total = client.get(f"/lines/{line}/cycle", params={"cycle_start": CYCLE})
    assert total.status_code == 200
    assert total.json()["cycle_total_qar"] == "250.00"
