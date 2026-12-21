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


def _total(line):
    resp = client.get(f"/lines/{line}/cycle", params={"cycle_start": CYCLE})
    assert resp.status_code == 200
    return resp.json()["cycle_total_qar"]


def test_r5_half_up_rounds_0_125_to_0_13():
    line = _line()
    resp = _post(line, "0.125")
    assert resp.status_code == 200
    assert resp.json()["cycle_total_qar"] == "0.13"
    assert _total(line) == "0.13"


def test_r5_rounds_down_below_half():
    line = _line()
    resp = _post(line, "0.124")
    assert resp.status_code == 200
    assert resp.json()["cycle_total_qar"] == "0.12"


def test_r5_whole_amount_shown_with_two_decimals():
    line = _line()
    resp = _post(line, "10")
    assert resp.status_code == 200
    assert resp.json()["cycle_total_qar"] == "10.00"


def test_r5_cap_is_returned_with_two_decimals():
    line = _line()
    put = client.put(f"/lines/{line}/cap", json={"cap_qar": "250.5"})
    assert put.status_code == 200
    resp = client.get(f"/lines/{line}/cycle", params={"cycle_start": CYCLE})
    assert resp.status_code == 200
    body = resp.json()
    assert body["cap_qar"] == "250.50"
    assert Decimal(body["cap_qar"]) == Decimal("250.50")
