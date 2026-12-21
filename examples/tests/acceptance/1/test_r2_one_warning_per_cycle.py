import uuid

from fastapi.testclient import TestClient

from billshock.app import app

client = TestClient(app)
CYCLE_A = "2026-12-01"
CYCLE_B = "2027-01-01"


def _line():
    return f"line-{uuid.uuid4().hex[:8]}"


def _post(line, amount, cycle):
    return client.post(
        f"/lines/{line}/events",
        json={"amount_qar": amount, "cycle_start": cycle},
    )


def _warnings(line, cycle):
    resp = client.get(f"/lines/{line}/warnings", params={"cycle_start": cycle})
    assert resp.status_code == 200
    return resp.json()["warnings"]


def test_r2_single_warning_when_many_events_cross_threshold():
    line = _line()
    assert _post(line, "240.00", CYCLE_A).status_code == 200
    assert _post(line, "10.00", CYCLE_A).status_code == 200
    assert _post(line, "5.00", CYCLE_A).status_code == 200
    assert _warnings(line, CYCLE_A) == ["80%"]


def test_r2_warning_is_sent_again_in_a_new_cycle():
    line = _line()
    assert _post(line, "240.00", CYCLE_A).status_code == 200
    assert _post(line, "240.00", CYCLE_B).status_code == 200
    assert _warnings(line, CYCLE_A) == ["80%"]
    assert _warnings(line, CYCLE_B) == ["80%"]
