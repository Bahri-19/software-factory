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


def test_r4_other_elapsed_values():
    for sec, rem in ((7200, 79200), (86000, 400), (12345, 74055)):
        l = line()
        swap(l)
        assert act(l, "port_out", sec).json()["seconds_remaining"] == rem


def test_r4_rounds_down_fraction():
    l = line()
    swap(l)
    body = {"action": "port_out", "at": "2026-12-01T10:00:00.500+03:00"}
    r = client.post(f"/lines/{l}/actions", json=body)
    assert r.status_code == 423
    assert r.json()["seconds_remaining"] == 86399


def test_r5_boundary_other_swap():
    l = line()
    swap(l, 777)
    assert act(l, "password_reset", 777 + 86399).status_code == 423
    assert act(l, "password_reset", 777 + 86400).status_code == 200
    assert act(l, "money_transfer", 777 + 86400, "900.00").status_code == 200
