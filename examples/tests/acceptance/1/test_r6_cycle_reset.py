import uuid
from decimal import Decimal

from fastapi.testclient import TestClient

from billshock.app import app

client = TestClient(app)
OLD_CYCLE = "2026-11-01"
NEW_CYCLE = "2026-12-01"


def _line():
    return f"line-{uuid.uuid4().hex[:8]}"


def _post(line, amount, cycle):
    return client.post(
        f"/lines/{line}/events",
        json={"amount_qar": amount, "cycle_start": cycle},
    )


def _total(line, cycle):
    resp = client.get(f"/lines/{line}/cycle", params={"cycle_start": cycle})
    assert resp.status_code == 200
    return resp.json()["cycle_total_qar"]


def test_r6_total_resets_to_zero_in_new_cycle():
    line = _line()
    assert _post(line, "250.00", OLD_CYCLE).status_code == 200

    # Without a reset this would be 310.00 and be rejected against the 300.00 cap.
    resp = _post(line, "60.00", NEW_CYCLE)
    assert resp.status_code == 200
    assert resp.json()["cycle_total_qar"] == "60.00"
    assert _total(line, NEW_CYCLE) == "60.00"


def test_r6_old_cycle_total_is_unaffected_by_new_cycle():
    line = _line()
    assert _post(line, "250.00", OLD_CYCLE).status_code == 200
    assert _post(line, "60.00", NEW_CYCLE).status_code == 200
    assert Decimal(_total(line, OLD_CYCLE)) == Decimal("250.00")


def test_r6_new_cycle_starts_at_zero_for_untouched_line():
    line = _line()
    assert _post(line, "250.00", OLD_CYCLE).status_code == 200
    assert Decimal(_total(line, NEW_CYCLE)) == Decimal("0.00")
