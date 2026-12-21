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


def _override(line, action, sec, code):
    return client.post(
        f"/lines/{line}/overrides",
        json={"action": action, "at": _t(sec), "reason_code": code},
    )


def _audit(line):
    return client.get(f"/lines/{line}/audit").json()["records"]


def test_r6_override_for_big_transfer_is_one_shot():
    line = _line()
    _swap(line, 0)
    assert _override(line, "money_transfer", 5, "VERIFIED_ID_CALLBACK").status_code == 200
    assert _act(line, "money_transfer", 6, "900.00").status_code == 200
    assert _act(line, "money_transfer", 7, "900.00").status_code == 423


def test_r6_codes_are_case_sensitive_and_exact():
    line = _line()
    _swap(line, 0)
    for bad in ("verified_in_store", "VERIFIED", "", "FRAUD_TEAM_APPROVED "):
        assert _override(line, "port_out", 5, bad).status_code == 422
    assert _act(line, "port_out", 6).status_code == 423


def test_r6_override_on_one_line_does_not_leak_to_another():
    a, b = _line(), _line()
    _swap(a, 0)
    _swap(b, 0)
    _override(a, "port_out", 5, "FRAUD_TEAM_APPROVED")
    assert _act(b, "port_out", 6).status_code == 423
    assert _act(a, "port_out", 6).status_code == 200


def test_r7_audit_records_override_use_and_sequence():
    line = _line()
    _swap(line, 0)
    _act(line, "password_reset", 10)
    _override(line, "password_reset", 20, "VERIFIED_IN_STORE")
    _act(line, "password_reset", 30)
    _act(line, "password_reset", 40)
    recs = _audit(line)
    assert [r["decision"] for r in recs] == ["blocked", "override", "allowed", "blocked"]
    assert [r["timestamp"] for r in recs] == [_t(10), _t(20), _t(30), _t(40)]
    assert recs[1]["reason_code"] == "VERIFIED_IN_STORE"
    assert recs[2]["reason_code"] == "VERIFIED_IN_STORE"
    assert recs[3]["reason_code"] is None


def test_r7_invalid_override_not_recorded_and_audit_read_is_idempotent():
    line = _line()
    _swap(line, 0)
    _override(line, "port_out", 5, "NOPE")
    assert _audit(line) == []
    _act(line, "bundle_purchase", 6)
    assert _audit(line) == _audit(line)
    assert len(_audit(line)) == 1
