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


def test_r7_records_in_order():
    l = line()
    swap(l)
    act(l, "balance_check", 10)
    act(l, "port_out", 20)
    override(l, "port_out", 30, "FRAUD_TEAM_APPROVED")
    act(l, "port_out", 40)
    recs = audit(l)
    assert [r["decision"] for r in recs] == ["allowed", "blocked", "override", "allowed"]
    assert [r["action"] for r in recs] == ["balance_check", "port_out", "port_out", "port_out"]
    assert all(r["line_id"] == l for r in recs)
    assert recs[1]["timestamp"] == ts(20)
    assert recs[0]["reason_code"] is None
    assert recs[2]["reason_code"] == "FRAUD_TEAM_APPROVED"


def test_r7_log_is_stable():
    l = line()
    swap(l)
    act(l, "port_out", 20)
    first = audit(l)
    act(l, "balance_check", 21)
    again = audit(l)
    assert again[:1] == first and len(again) == 2
