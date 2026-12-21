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


def override(l, action, sec, code, amount=None):
    body = {"action": action, "at": ts(sec), "reason_code": code}
    if amount is not None:
        body["amount_qar"] = amount
    return client.post(f"/lines/{l}/overrides", json=body)


def audit(l):
    r = client.get(f"/lines/{l}/audit")
    assert r.status_code == 200
    return r.json()["records"]


def test_r6_override_for_transfer_is_per_action():
    l = line()
    swap(l)
    assert override(l, "money_transfer", 9, "VERIFIED_ID_CALLBACK", "750.00").status_code == 200
    assert act(l, "port_out", 10).status_code == 423
    assert act(l, "money_transfer", 11, "750.00").status_code == 200
    assert act(l, "money_transfer", 12, "750.00").status_code == 423


def test_r6_override_line_scoped_and_lowercase_rejected():
    a, b = line(), line()
    swap(a)
    swap(b)
    assert override(a, "port_out", 9, "verified_in_store").status_code == 422
    assert override(a, "port_out", 9, "VERIFIED_IN_STORE").status_code == 200
    assert act(b, "port_out", 10).status_code == 423


def test_r6_override_when_not_blocked_409():
    l = line()
    swap(l)
    assert override(l, "balance_check", 9, "VERIFIED_IN_STORE").status_code == 409
    assert audit(l) == []
