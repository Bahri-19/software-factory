import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from simguard.app import app

client = TestClient(app)
QAT = timezone(timedelta(hours=3))
BASE = datetime(2026, 12, 1, 10, 0, 0, tzinfo=QAT)


def _line():
    return f"line-{uuid.uuid4().hex[:8]}"


def _t(sec):
    return (BASE + timedelta(seconds=sec)).isoformat()


def _swap(line, sec):
    return client.post(f"/lines/{line}/swaps", json={"at": _t(sec)})


def _act(line, action, sec, amount=None):
    body = {"action": action, "at": _t(sec)}
    if amount is not None:
        body["amount_qar"] = amount
    return client.post(f"/lines/{line}/actions", json=body)


def test_r3_money_transfer_exactly_500_allowed():
    line = _line()
    _swap(line, 0)
    resp = _act(line, "money_transfer", 600, "500.00")
    assert resp.status_code == 200
    assert resp.json()["decision"] == "allowed"


def test_r3_money_transfer_500_01_blocked_boundary():
    line = _line()
    _swap(line, 0)
    assert _act(line, "money_transfer", 600, "500.01").status_code == 423


def test_r3_balance_check_allowed():
    line = _line()
    _swap(line, 0)
    assert _act(line, "balance_check", 600).status_code == 200


def test_r3_bundle_purchase_allowed():
    line = _line()
    _swap(line, 0)
    assert _act(line, "bundle_purchase", 600).status_code == 200
