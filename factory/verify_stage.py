"""Verify. A job that wrote none of the code grades it. Gates, cheapest first:
frozen files unchanged -> visible acceptance tests -> HOLDOUT tests fetched from the hidden repo -> anti-cheat scan
-> bandit -> gitleaks -> coverage -> mutation score. Writes adlc/<id>/scorecard.json. Hard gates stop the line
(andon: the ticket goes to blocked with the reason); warn gates go on the scorecard and the change request."""
import json, os, shutil, subprocess, sys, tempfile
import xml.etree.ElementTree as ET
import lib, checks, item_manifest, quality
from lib import block, comment

STAGE = "verify"


def pytest_counts(path, extra=()):
    fd, xml = tempfile.mkstemp(suffix=".xml")
    os.close(fd)
    r = subprocess.run(["python3", "-m", "pytest", path, "-q", "-p", "no:cacheprovider", f"--junitxml={xml}", *extra],
                       capture_output=True, text=True, timeout=900)
    failed, total = [], 0
    try:
        for case in ET.parse(xml).getroot().iter("testcase"):
            total += 1
            if case.find("failure") is not None or case.find("error") is not None:
                failed.append(f"{case.get('classname', '').split('.')[-1]}::{case.get('name')}")
    except ET.ParseError:
        pass
    os.unlink(xml)
    return {"passed": total - len(failed), "total": total, "failed": failed, "rc": r.returncode,
            "tail": "\n".join((r.stdout + r.stderr).strip().splitlines()[-15:])}


def main():
    lib.need_ticket(STAGE)
    lib.clone_ticket()
    iid = lib.ID
    pkg = item_manifest.load(iid)
    visible_dir, holdout_dir = f"tests/acceptance/{iid}", f"holdout/{iid}"
    gates = lib.cfg("gates", {})
    hard, warn = [], []

    frozen = lib.frozen_commit() or block("cannot find the specs commit that froze the tests", STAGE)
    if touched := lib.git("diff", "--name-only", frozen, "HEAD", "--", *lib.cfg("frozen_paths", [])).split():
        block("frozen files changed after the specs stage", STAGE, "\n".join(f"- `{p}`" for p in touched[:10]))

    vis = pytest_counts(visible_dir)
    print(f"visible: {vis['passed']}/{vis['total']}")
    if vis["total"] == 0 or vis["failed"]:
        hard.append(f"visible acceptance tests: {vis['passed']}/{vis['total']} pass")

    try:
        files = lib.holdout_files()
    except lib.GitLabError as e:
        block(f"cannot fetch the holdout tests: {e}", STAGE)
    for p, c in files.items():
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "w", encoding="utf-8").write(c)
    hold = pytest_counts(holdout_dir) if files else {"passed": 0, "total": 0, "failed": [], "tail": ""}
    shutil.rmtree("holdout", ignore_errors=True)          # never committed, never left on disk
    rate = hold["passed"] / hold["total"] if hold["total"] else 0.0
    print(f"holdout: {hold['passed']}/{hold['total']} ({rate:.0%})")
    if rate < float(gates.get("holdout_min_pass_rate", 1.0)):
        hard.append(f"holdout tests the builder never saw: {hold['passed']}/{hold['total']} pass")

    contract = lib.read(f"adlc/{iid}/intent.md", "") + "\n" + lib.read(f"adlc/{iid}/specs.md", "")
    cheats = checks.anticheat_scan(pkg, visible_dir, contract)    # values the signed contract names are not cheats
    if cheats and gates.get("anticheat", "hard") == "hard":
        hard.append(f"anti-cheat scan: {len(cheats)} finding(s)")

    band = quality.bandit(pkg)
    if band.get("high", 0) > int(gates.get("bandit_high_max", 0)):
        hard.append(f"bandit: {band.get('high')} high-severity finding(s)")
    leaks = quality.gitleaks(".")
    if leaks.get("leaks", 0) > int(gates.get("secrets_max", 0)):
        hard.append(f"gitleaks: {leaks.get('leaks')} secret(s) in the branch")

    cov = quality.coverage(pkg, visible_dir)
    dead = cov.get("dead_modules") or []
    if dead and gates.get("dead_modules", "hard") == "hard":       # shipped code no test ever runs: a hiding place
        hard.append(f"{len(dead)} module(s) that no test ever executes: {', '.join(dead[:5])}")
    if cov.get("ok") and cov["percent"] < float(gates.get("coverage_min", 80)):
        warn.append(f"coverage {cov['percent']:.0f}% is under {gates.get('coverage_min')}%")
    mut = quality.mutation(pkg, visible_dir) if not hard else {"ok": False, "error": "skipped: a hard gate failed"}
    if mut.get("ok") and mut["score"] < float(gates.get("mutation_min", 0.6)):
        warn.append(f"mutation score {mut['score']:.0%} is under {float(gates.get('mutation_min')):.0%}: "
                    f"the frozen tests miss some injected bugs")

    vis_rate = vis["passed"] / vis["total"] if vis["total"] else 0.0
    card = {"ticket": int(iid), "package": pkg,
            "visible": {k: vis[k] for k in ("passed", "total", "failed")},
            "holdout": {k: hold[k] for k in ("passed", "total", "failed")},
            "holdout_gap": round(vis_rate - rate, 4),
            "anticheat_findings": cheats, "bandit_high": band.get("high"), "bandit_medium": band.get("medium"),
            "secrets": leaks.get("leaks"), "coverage": cov.get("percent"), "dead_modules": dead,
            "mutation_score": mut.get("score"), "mutants": {k: mut.get(k) for k in ("killed", "survived", "timeout")},
            "hard_failures": hard, "warnings": warn, "pipeline": int(lib.ENV("CI_PIPELINE_ID", "0") or 0)}
    lib.write_json(f"adlc/{iid}/scorecard.json", card)
    lib.commit_push(f"verify: scorecard for ticket #{iid} ({'pass' if not hard else 'fail'})", [f"adlc/{iid}/scorecard.json"])
    for k, v in (("visible_pass_rate", vis_rate), ("holdout_pass_rate", rate), ("holdout_gap", card["holdout_gap"]),
                 ("coverage", cov.get("percent")), ("mutation_score", mut.get("score")),
                 ("anticheat_findings", len(cheats))):
        if isinstance(v, (int, float)):
            print(f"metric:{k}={v}")

    mut_cell = "n/a" if not mut.get("ok") else \
        f"{mut['score']:.0%} ({mut['killed']} of {mut['killed'] + mut['survived']} mutants killed)"
    cov_cell = f"{round(cov['percent'])}%" if cov.get("ok") else "n/a"
    table = "\n".join([
        "| Gate | Result |", "|---|---|",
        f"| Visible acceptance tests | {vis['passed']}/{vis['total']} |",
        f"| Holdout tests (hidden from the builder) | {hold['passed']}/{hold['total']} |",
        f"| Anti-cheat scan | {len(cheats)} finding(s) |",
        f"| Bandit high / medium | {band.get('high', '?')} / {band.get('medium', '?')} |",
        f"| Secrets (gitleaks) | {leaks.get('leaks', '?')} |",
        f"| Coverage | {cov_cell} |",
        f"| Modules no test executes | {len(dead)} |",
        f"| Mutation score | {mut_cell} |"])
    if hard:
        details = table + "\n\n" + "\n".join(f"- {h}" for h in hard)
        if hold["failed"]:
            details += "\n\nHoldout failures (names only, the tests stay hidden):\n" + \
                       "\n".join(f"- `{f}`" for f in hold["failed"][:10])
        if cheats:
            details += "\n\nAnti-cheat:\n" + "\n".join(f"- `{c['file']}:{c['line']}` {c['rule']}: {c['detail']}"
                                                     for c in cheats[:10])
        block("the verify gates failed", STAGE, details)
    comment("**Verify stage: every hard gate passed.**\n\n" + table +
            ("\n\nWarnings:\n" + "\n".join(f"- {w}" for w in warn) if warn else ""))
    print("GATES OPEN")
    return 0


if __name__ == "__main__":
    sys.exit(main())
