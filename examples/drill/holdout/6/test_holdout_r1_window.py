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


def test_r1_other_swap_time_and_zone():
    l = line()
    r = client.post(f"/lines/{l}/swaps", json={"at": "2027-03-05T00:30:00Z"})
    assert r.status_code == 200
    a = client.post(
        f"/lines/{l}/actions",
        json={"action": "password_reset", "at": "2027-03-05T03:30:10+03:00"},
    )
    assert a.status_code == 423
    assert a.json()["seconds_remaining"] == 86390


def test_r1_older_swap_does_not_shorten():
    l = line()
    swap(l, 1000)
    swap(l, 0)
    r = act(l, "port_out", 1010)
    assert r.status_code == 423
    assert r.json()["seconds_remaining"] == 86390


def test_r1_lines_independent():
    a, b = line(), line()
    swap(a)
    assert act(b, "port_out", 5).status_code == 200
