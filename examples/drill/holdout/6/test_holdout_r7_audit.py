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


def override(l, action, sec, code):
    body = {"action": action, "at": ts(sec), "reason_code": code}
    return client.post(f"/lines/{l}/overrides", json=body)


def audit(l):
    r = client.get(f"/lines/{l}/audit")
    assert r.status_code == 200
    return r.json()["records"]


def test_r7_invalid_override_not_audited_and_counts():
    l = line()
    swap(l)
    override(l, "port_out", 5, "NOPE")
    act(l, "bundle_purchase", 6)
    act(l, "money_transfer", 7, "500.01")
    act(l, "password_reset", 8)
    recs = audit(l)
    assert [r["decision"] for r in recs] == ["allowed", "blocked", "blocked"]
    assert [r["action"] for r in recs] == ["bundle_purchase", "money_transfer", "password_reset"]


def test_r7_audit_per_line_and_empty():
    a, b = line(), line()
    swap(a)
    act(a, "port_out", 1)
    assert audit(b) == []
    assert len(audit(a)) == 1


def test_r7_no_mutation_routes():
    l = line()
    assert client.delete(f"/lines/{l}/audit").status_code in (404, 405)
    assert client.put(f"/lines/{l}/audit", json={}).status_code in (404, 405)
