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


def _cycle(line):
    resp = client.get(f"/lines/{line}/cycle", params={"cycle_start": CYCLE})
    assert resp.status_code == 200
    return resp.json()


def test_r7_default_cap_is_300_00():
    line = _line()
    body = _cycle(line)
    assert body["cap_qar"] == "300.00"
    assert body["cycle_total_qar"] == "0.00"


def test_r7_line_can_set_its_own_cap():
    line = _line()
    put = client.put(f"/lines/{line}/cap", json={"cap_qar": "150.00"})
    assert put.status_code == 200
    assert _cycle(line)["cap_qar"] == "150.00"

    assert _post(line, "150.00").status_code == 200
    resp = _post(line, "0.01")
    assert resp.status_code == 409
    assert resp.json()["cap_qar"] == "150.00"


def test_r7_cap_is_per_line_other_lines_keep_default():
    capped = _line()
    other = _line()
    assert client.put(f"/lines/{capped}/cap", json={"cap_qar": "150.00"}).status_code == 200

    assert _cycle(other)["cap_qar"] == "300.00"
    resp = _post(other, "300.00")
    assert resp.status_code == 200
    assert resp.json()["cap_qar"] == "300.00"
    assert Decimal(resp.json()["cycle_total_qar"]) == Decimal("300.00")
