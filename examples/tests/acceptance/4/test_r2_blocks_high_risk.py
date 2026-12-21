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


def test_r2_port_out_locked_in_window():
    line = _line()
    _swap(line, 0)
    assert _act(line, "port_out", 600).status_code == 423


def test_r2_password_reset_locked_in_window():
    line = _line()
    _swap(line, 0)
    assert _act(line, "password_reset", 600).status_code == 423


def test_r2_money_transfer_500_01_locked():
    line = _line()
    _swap(line, 0)
    assert _act(line, "money_transfer", 600, "500.01").status_code == 423


def test_r2_no_swap_means_no_block():
    line = _line()
    assert _act(line, "port_out", 600).status_code == 200
