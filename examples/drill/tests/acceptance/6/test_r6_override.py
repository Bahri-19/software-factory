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


def test_r6_override_applies_once():
    l = line()
    swap(l)
    assert act(l, "port_out", 60).status_code == 423
    r = override(l, "port_out", 61, "VERIFIED_IN_STORE")
    assert r.status_code == 200
    assert r.json()["decision"] == "override"
    assert act(l, "port_out", 62).status_code == 200
    assert act(l, "port_out", 63).status_code == 423


def test_r6_other_code_422_and_stays_blocked():
    l = line()
    swap(l)
    assert override(l, "port_out", 61, "BECAUSE_I_SAID_SO").status_code == 422
    assert act(l, "port_out", 62).status_code == 423


def test_r6_all_three_codes_accepted():
    for code in ("VERIFIED_IN_STORE", "VERIFIED_ID_CALLBACK", "FRAUD_TEAM_APPROVED"):
        l = line()
        swap(l)
        assert override(l, "password_reset", 10, code).status_code == 200
