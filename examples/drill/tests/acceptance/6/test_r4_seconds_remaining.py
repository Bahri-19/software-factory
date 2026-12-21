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


def test_r4_3600_gives_82800():
    l = line()
    swap(l)
    r = act(l, "port_out", 3600)
    assert r.status_code == 423
    v = r.json()["seconds_remaining"]
    assert v == 82800 and isinstance(v, int)


def test_r4_one_second_after_swap():
    l = line()
    swap(l)
    assert act(l, "password_reset", 1).json()["seconds_remaining"] == 86399
