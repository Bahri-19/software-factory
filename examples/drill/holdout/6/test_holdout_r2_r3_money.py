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


def test_r2_transfer_boundaries_other_values():
    l = line()
    swap(l)
    assert act(l, "money_transfer", 5, "1000.00").status_code == 423
    assert act(l, "money_transfer", 5, "500.001").status_code == 423
    assert act(l, "money_transfer", 5, "600").status_code == 423


def test_r3_small_transfers_allowed():
    l = line()
    swap(l)
    for amt in ("0.01", "499.99", "500", "500.0"):
        assert act(l, "money_transfer", 5, amt).status_code == 200


def test_r3_transfer_missing_amount_422():
    assert act(line(), "money_transfer", 5).status_code == 422
