import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from simguard.app import app

client = TestClient(app)
UTC = timezone.utc
BASE = datetime(2027, 3, 15, 23, 30, 5, tzinfo=UTC)


def _line():
    return f"sim-{uuid.uuid4().hex[:10]}"


def _t(sec):
    return (BASE + timedelta(seconds=sec)).isoformat()


def _swap(line, sec):
    return client.post(f"/lines/{line}/swaps", json={"at": _t(sec)})


def _act(line, action, sec, amount=None):
    body = {"action": action, "at": _t(sec)}
    if amount is not None:
        body["amount_qar"] = amount
    return client.post(f"/lines/{line}/actions", json=body)


def test_r2_money_transfer_large_and_just_over():
    line = _line()
    _swap(line, 0)
    assert _act(line, "money_transfer", 1, "10000.00").status_code == 423
    assert _act(line, "money_transfer", 2, "500.10").status_code == 423


def test_r2_high_risk_blocked_at_swap_instant():
    line = _line()
    _swap(line, 0)
    assert _act(line, "port_out", 0).status_code == 423


def test_r3_small_transfers_allowed_inside_window():
    line = _line()
    _swap(line, 0)
    for amount in ("0.01", "499.99", "500.00"):
        assert _act(line, "money_transfer", 7200, amount).status_code == 200


def test_r3_low_risk_repeatable_and_not_consumed_by_blocks():
    line = _line()
    _swap(line, 0)
    assert _act(line, "balance_check", 10).status_code == 200
    assert _act(line, "balance_check", 11).status_code == 200
    assert _act(line, "bundle_purchase", 12).status_code == 200


def test_r4_seconds_remaining_other_values():
    line = _line()
    _swap(line, 0)
    for elapsed in (1, 59, 43200, 86398):
        resp = _act(line, "password_reset", elapsed)
        assert resp.status_code == 423
        assert resp.json()["seconds_remaining"] == 86400 - elapsed


def test_r4_seconds_remaining_uses_latest_swap():
    line = _line()
    _swap(line, 0)
    _swap(line, 1000)
    assert _act(line, "port_out", 1600).json()["seconds_remaining"] == 86400 - 600
