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


def _audit(line):
    resp = client.get(f"/lines/{line}/audit")
    assert resp.status_code == 200
    return resp.json()["records"]


def test_r7_three_decisions_recorded_in_order():
    line = _line()
    _swap(line, 0)
    _act(line, "balance_check", 10)
    _act(line, "port_out", 20)
    client.post(
        f"/lines/{line}/overrides",
        json={"action": "port_out", "at": _t(30), "reason_code": "VERIFIED_ID_CALLBACK"},
    )
    recs = _audit(line)
    assert len(recs) == 3
    assert [r["decision"] for r in recs] == ["allowed", "blocked", "override"]
    assert [r["action"] for r in recs] == ["balance_check", "port_out", "port_out"]
    assert [r["timestamp"] for r in recs] == [_t(10), _t(20), _t(30)]
    assert all(r["line_id"] == line for r in recs)
    assert recs[0]["reason_code"] is None
    assert recs[1]["reason_code"] is None
    assert recs[2]["reason_code"] == "VERIFIED_ID_CALLBACK"


def test_r7_earlier_records_unchanged_by_later_ones():
    line = _line()
    _swap(line, 0)
    _act(line, "port_out", 20)
    first = _audit(line)
    _act(line, "balance_check", 30)
    _act(line, "port_out", 40)
    later = _audit(line)
    assert len(later) == 3
    assert later[0] == first[0]


def test_r7_audit_is_per_line():
    a, b = _line(), _line()
    _act(a, "balance_check", 5)
    assert len(_audit(a)) == 1
    assert _audit(b) == []
