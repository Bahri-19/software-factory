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


def test_r1_warns_when_total_reaches_240():
    line = _line()
    resp = _post(line, "240.00")
    assert resp.status_code == 200
    body = resp.json()
    assert body["cycle_total_qar"] == "240.00"
    assert Decimal(body["cap_qar"]) == Decimal("300.00")
    assert body["warned"] is True

    warnings = client.get(f"/lines/{line}/warnings", params={"cycle_start": CYCLE})
    assert warnings.status_code == 200
    assert warnings.json()["warnings"] == ["80%"]


def test_r1_no_warning_below_240():
    line = _line()
    resp = _post(line, "239.99")
    assert resp.status_code == 200
    body = resp.json()
    assert Decimal(body["cycle_total_qar"]) == Decimal("239.99")
    assert body["warned"] is False

    warnings = client.get(f"/lines/{line}/warnings", params={"cycle_start": CYCLE})
    assert warnings.status_code == 200
    assert warnings.json()["warnings"] == []
