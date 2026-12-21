import os, sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "factory"))
import scoreboard  # noqa: E402

NOW = datetime(2026, 12, 20, tzinfo=timezone.utc)
ISSUES = [
    {"iid": 1, "title": "merged clean", "created_at": "2026-12-06T08:00:00Z", "state": "closed", "labels": ["state::done"]},
    {"iid": 2, "title": "blocked", "created_at": "2026-12-07T08:00:00Z", "state": "opened", "labels": ["state::blocked"]},
    {"iid": 3, "title": "merged after rework", "created_at": "2026-12-08T00:00:00Z", "state": "closed", "labels": []},
    {"iid": 4, "title": "draft", "created_at": "2026-12-09T00:00:00Z", "state": "opened", "labels": ["state::draft"]},
]
MRS = [
    {"iid": 10, "source_branch": "adlc/1-x", "state": "merged", "merged_at": "2026-12-06T10:00:00Z", "web_url": "u1"},
    {"iid": 11, "source_branch": "adlc/3-y", "state": "closed", "merged_at": None},
    {"iid": 12, "source_branch": "adlc/3-y", "state": "merged", "merged_at": "2026-12-08T06:00:00Z", "web_url": "u3"},
    {"iid": 13, "source_branch": "refactor/z", "state": "merged", "merged_at": "2026-12-08T06:00:00Z"},
]
LEDGERS = {
    1: [{"stage": "specs", "result": "pass", "cost_usd": 0.5, "seconds": 10, "pipeline": 1},
        {"stage": "build", "result": "pass", "cost_usd": 1.0, "seconds": 20, "pipeline": 1}],
    2: [{"stage": "specs", "result": "pass", "cost_usd": 0.25, "seconds": 5, "pipeline": 2},
        {"stage": "build", "result": "blocked", "cost_usd": 0.25, "seconds": 5, "pipeline": 2}],
    3: [{"stage": "specs", "result": "fail", "cost_usd": 0.5, "seconds": 5, "pipeline": 3},
        {"stage": "specs", "result": "pass", "cost_usd": 0.5, "seconds": 5, "pipeline": 4},
        {"stage": "build", "result": "pass", "cost_usd": 1.0, "seconds": 5, "pipeline": 4, "round": 3},
        {"stage": "verify", "result": "pass", "cost_usd": 0, "seconds": 5, "pipeline": 4, "mutation_score": 0.8}],
}
SCORECARDS = {3: {"visible": {"passed": 10, "total": 10}, "holdout": {"passed": 8, "total": 10},
                  "judge": {"verdict": "approve", "satisfaction": 0.9}}}


def run():
    return scoreboard.compute(ISSUES, MRS, LEDGERS, SCORECARDS, now=NOW)


def by_id(data):
    return {t["id"]: t for t in data["tickets"]}


def test_lead_time_uses_merged_mr():
    t = by_id(run())
    assert t[1]["lead_time_h"] == 2.0
    assert t[3]["lead_time_h"] == 6.0
    assert t[2]["lead_time_h"] is None


def test_states():
    t = by_id(run())
    assert t[1]["state"] == "merged" and t[2]["state"] == "blocked" and t[4]["state"] == "draft"
    assert t[4]["picked_up"] is False


def test_yield_and_change_fail():
    o = run()["overall"]
    assert o["merged"] == 2 and o["picked_up"] == 3
    assert o["first_pass_yield_pct"] == 50.0
    assert o["change_fail_rate_pct"] == 66.7


def test_rework_counts_reruns_and_rounds():
    t = by_id(run())
    assert t[1]["rework"] == 0
    assert t[3]["rework"] == 1 + 2


def test_costs():
    o = run()["overall"]
    assert o["cost_usd_total"] == 4.0
    assert o["cost_per_ticket_usd"] == round(4.0 / 3, 4)
    assert o["cost_per_merged_ticket_usd"] == 1.75


def test_holdout_gap_mutation_satisfaction():
    t, o = by_id(run()), run()["overall"]
    assert t[3]["holdout_gap_pct"] == 20.0
    assert t[3]["mutation_score"] == 0.8
    assert o["satisfaction_mean"] == 0.9


def test_stage_pass_rate_excludes_skipped():
    stages = {s["stage"]: s for s in run()["stages"]}
    assert stages["specs"]["pass_rate_pct"] == 75.0
    assert stages["build"]["pass_rate_pct"] == 66.7
    assert stages["specs"]["tickets_reached"] == 3


def test_html_renders():
    html = scoreboard.render_html(run())
    assert "Scoreboard" in html and "#3" in html and "ledger.jsonl + the GitLab API" in html
