import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from simguard.app import app

client = TestClient(app)
UTC = timezone.utc
BASE = datetime(2027, 3, 15, 23, 30, 5, tzinfo=UTC)


def _line():
    return f"sim-{uuid.uuid4().hex[:10]}"


def _t(sec, tz=UTC):
    return (BASE + timedelta(seconds=sec)).astimezone(tz).isoformat()


def _swap(line, sec, tz=UTC):
    return client.post(f"/lines/{line}/swaps", json={"at": _t(sec, tz)})


def _act(line, action, sec, tz=UTC, amount=None):
    body = {"action": action, "at": _t(sec, tz)}
    if amount is not None:
        body["amount_qar"] = amount
    return client.post(f"/lines/{line}/actions", json=body)


def test_r1_window_end_with_other_offset_and_date_rollover():
    line = _line()
    tz = timezone(timedelta(hours=3))
    resp = _swap(line, 0, tz)
    assert resp.status_code == 201
    end = datetime.fromisoformat(resp.json()["window_ends_at"])
    assert end == BASE + timedelta(seconds=86400)


def test_r1_older_swap_does_not_shorten_window():
    line = _line()
    _swap(line, 5000)
    _swap(line, 0)
    assert _act(line, "port_out", 5000 + 86399).status_code == 423
    assert _act(line, "port_out", 5000 + 86400).status_code == 200


def test_r5_boundary_mixed_offsets():
    line = _line()
    _swap(line, 0, timezone(timedelta(hours=3)))
    assert _act(line, "password_reset", 86399, UTC).status_code == 423
    assert _act(line, "password_reset", 86400, timezone(timedelta(hours=-5))).status_code == 200


def test_r5_money_transfer_boundary_for_big_amount():
    line = _line()
    _swap(line, 0)
    assert _act(line, "money_transfer", 86399, amount="1200.00").status_code == 423
    assert _act(line, "money_transfer", 86400, amount="1200.00").status_code == 200
