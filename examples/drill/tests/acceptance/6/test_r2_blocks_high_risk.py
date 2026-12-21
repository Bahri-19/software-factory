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


def test_r2_port_out_and_password_reset_locked():
    l = line()
    swap(l)
    assert act(l, "port_out", 60).status_code == 423
    assert act(l, "password_reset", 60).status_code == 423


def test_r2_transfer_above_500_locked():
    l = line()
    swap(l)
    r = act(l, "money_transfer", 60, "500.01")
    assert r.status_code == 423
    assert r.json()["decision"] == "blocked"


def test_r2_unknown_action_422():
    assert act(line(), "teleport", 0).status_code == 422
