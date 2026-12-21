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


def test_r4_seconds_remaining_after_3600():
    line = _line()
    _swap(line, 0)
    resp = _act(line, "port_out", 3600)
    assert resp.status_code == 423
    value = resp.json()["seconds_remaining"]
    assert value == 82800
    assert isinstance(value, int)


def test_r4_seconds_remaining_immediately_after_swap():
    line = _line()
    _swap(line, 0)
    assert _act(line, "password_reset", 0).json()["seconds_remaining"] == 86400


def test_r4_seconds_remaining_last_second():
    line = _line()
    _swap(line, 0)
    assert _act(line, "port_out", 86399).json()["seconds_remaining"] == 1
