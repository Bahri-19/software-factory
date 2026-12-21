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


def test_r1_swap_returns_window_end_86400_seconds_later():
    line = _line()
    resp = _swap(line, 0)
    assert resp.status_code == 201
    end = datetime.fromisoformat(resp.json()["window_ends_at"])
    assert end - BASE == timedelta(seconds=86400)


def test_r1_window_blocks_until_86399():
    line = _line()
    _swap(line, 0)
    assert _act(line, "port_out", 86399).status_code == 423


def test_r1_newer_swap_restarts_window():
    line = _line()
    _swap(line, 0)
    resp = _swap(line, 40000)
    assert resp.status_code == 201
    end = datetime.fromisoformat(resp.json()["window_ends_at"])
    assert end - BASE == timedelta(seconds=40000 + 86400)
    assert _act(line, "port_out", 86400).status_code == 423
    assert _act(line, "port_out", 40000 + 86400).status_code == 200
