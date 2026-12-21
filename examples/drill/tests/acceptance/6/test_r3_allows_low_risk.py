import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from simswap_guard.app import app

client = TestClient(app)
BASE = datetime(2026, 12, 1, 10, 0, 0, tzinfo=timezone(timedelta(hours=3)))


def line():
    return f"line-{uuid.uuid4().hex[:8]}"


def ts(sec=0):
    return (BASE + timedelta(seconds=sec)).isoformat()


def swap(l, sec=0):
    r = client.post(f"/lines/{l}/swaps", json={"at": ts(sec)})
    assert r.status_code == 200
    return r


def act(l, action, sec, amount=None):
    body = {"action": action, "at": ts(sec)}
    if amount is not None:
        body["amount_qar"] = amount
    return client.post(f"/lines/{l}/actions", json=body)


def test_r3_transfer_500_allowed():
    l = line()
    swap(l)
    r = act(l, "money_transfer", 60, "500.00")
    assert r.status_code == 200
    assert r.json()["decision"] == "allowed"


def test_r3_low_risk_actions_allowed():
    l = line()
    swap(l)
    assert act(l, "balance_check", 60).status_code == 200
    assert act(l, "bundle_purchase", 60).status_code == 200
