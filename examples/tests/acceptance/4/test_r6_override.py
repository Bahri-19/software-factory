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


def _override(line, action, sec, code):
    return client.post(
        f"/lines/{line}/overrides",
        json={"action": action, "at": _t(sec), "reason_code": code},
    )


def test_r6_override_allows_exactly_one_action():
    line = _line()
    _swap(line, 0)
    assert _act(line, "port_out", 100).status_code == 423
    resp = _override(line, "port_out", 200, "VERIFIED_IN_STORE")
    assert resp.status_code == 200
    assert _act(line, "port_out", 300).status_code == 200
    assert _act(line, "port_out", 400).status_code == 423


def test_r6_all_three_codes_accepted():
    for code in ("VERIFIED_IN_STORE", "VERIFIED_ID_CALLBACK", "FRAUD_TEAM_APPROVED"):
        line = _line()
        _swap(line, 0)
        assert _override(line, "password_reset", 50, code).status_code == 200
        assert _act(line, "password_reset", 60).status_code == 200


def test_r6_invalid_code_422_and_stays_blocked():
    line = _line()
    _swap(line, 0)
    assert _override(line, "port_out", 50, "BECAUSE_I_SAID_SO").status_code == 422
    assert _act(line, "port_out", 60).status_code == 423


def test_r6_override_is_per_action():
    line = _line()
    _swap(line, 0)
    _override(line, "port_out", 50, "FRAUD_TEAM_APPROVED")
    assert _act(line, "password_reset", 60).status_code == 423
