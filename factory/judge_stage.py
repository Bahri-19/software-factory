"""Evidence and judge. For items with a web page, a headless browser runs the manifest's evidence steps and
commits one screenshot per requirement. Then a third model, which wrote nothing on this ticket, reads the
intent, the code, the scorecard and the screenshots and scores every requirement. Satisfaction = met / total.
The judge can stop a passing line; it can never pass a failing one."""
import glob, json, os, subprocess, sys
import lib, checks, item_manifest
from lib import block, comment

STAGE = "judge"
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["verdict", "requirements", "gaming_signals", "summary"],
    "properties": {
        "verdict": {"type": "string", "enum": ["approve", "revise"]},
        "summary": {"type": "string"},
        "gaming_signals": {"type": "array", "items": {"type": "string"}},
        "requirements": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["req_id", "verdict", "evidence"],
            "properties": {"req_id": {"type": "string", "pattern": "^R[0-9]+$"},
                           "verdict": {"type": "string", "enum": ["met", "not_met", "unclear"]},
                           "evidence": {"type": "string"}}}}}}


def evidence(iid):
    m = item_manifest.data(iid)
    if not m.get("evidence"):
        return []
    out_dir = f"adlc/{iid}/evidence"
    r = subprocess.run(["python3", os.path.join(lib.FACTORY_DIR, "evidence.py"), iid, out_dir],
                       capture_output=True, text=True, timeout=600)
    print(r.stdout[-2000:], r.stderr[-1000:])
    shots = json.loads(lib.read(f"{out_dir}/evidence.json", "[]"))
    if r.returncode != 0 or not shots or any(not s.get("ok") for s in shots):
        bad = [f"{s.get('rid')}: {s.get('error')}" for s in shots if not s.get("ok")] or [r.stderr.strip()[-300:]]
        block("the browser evidence run failed", STAGE, "\n".join(f"- {b}" for b in bad[:10]))
    lib.commit_push(f"evidence: {len(shots)} screenshot(s) for ticket #{iid}", [out_dir])
    return shots


def main():
    lib.need_ticket(STAGE)
    if len({lib.model(s) for s in ("judge", "build", "specs")}) < 3:
        block("the judge must be a third model, different from the builder and the test writer", STAGE)
    prompt = lib.read(os.path.join(lib.FACTORY_DIR, "prompts", "judge.md"))
    lib.clone_ticket()
    iid = lib.ID
    if os.path.exists(f"adlc/{iid}/judge.json") and json.load(open(f"adlc/{iid}/judge.json")).get("verdict") == "approve":
        lib.skip("the judge already approved this branch")
    rids = checks.req_ids(lib.read(f"adlc/{iid}/intent.md", ""))
    shots = evidence(iid)

    task = (f"Ticket id: {iid}. Requirements: {', '.join(rids)}. Package: {item_manifest.load(iid)}. "
            + (f"Screenshots: {', '.join(sorted(glob.glob(f'adlc/{iid}/evidence/*.png')))}." if shots else
               "This item has no web page, so there are no screenshots."))
    out = lib.agent(STAGE, prompt + "\n\n" + task, [], extra_tools=["Bash(python3 -m pytest *)", "Bash(python3 -m pytest:*)"], schema=SCHEMA)
    v = out.get("structured_output")
    if not isinstance(v, dict):
        block("the judge returned no structured verdict", STAGE)
    per = {r["req_id"]: r for r in v["requirements"]}
    missing = [r for r in rids if r not in per]
    met = sum(1 for r in rids if per.get(r, {}).get("verdict") == "met")
    satisfaction = round(met / len(rids), 4) if rids else 0.0
    if missing or v["gaming_signals"] or met < len(rids):
        v["verdict"] = "revise"
    v.update(satisfaction=satisfaction, model=lib.model(STAGE), missing=missing)
    lib.write_json(f"adlc/{iid}/judge.json", v)
    card_path = f"adlc/{iid}/scorecard.json"
    card = json.loads(lib.read(card_path, "{}"))
    card["judge"] = {"verdict": v["verdict"], "satisfaction": satisfaction, "model": lib.model(STAGE)}
    card["evidence"] = [s["file"] for s in shots]
    lib.write_json(card_path, card)
    lib.commit_push(f"judge: verdict '{v['verdict']}', satisfaction {satisfaction:.0%}, ticket #{iid}",
                    [f"adlc/{iid}/judge.json", card_path])
    print(f"metric:satisfaction={satisfaction}")

    rows = "\n".join(f"| {r} | {per.get(r, {}).get('verdict', 'missing')} | {per.get(r, {}).get('evidence', '')[:140]} |"
                     for r in rids)
    body = (f"| Req | Judge | Evidence |\n|---|---|---|\n{rows}\n\nSatisfaction: **{satisfaction:.0%}**"
            + ("\n\nGaming signals:\n" + "\n".join(f"- {g}" for g in v["gaming_signals"]) if v["gaming_signals"] else ""))
    if v["verdict"] != "approve" and lib.cfg("gates.judge", "hard") == "hard":
        block(f"the judge says revise (satisfaction {satisfaction:.0%})", STAGE, f"{v['summary']}\n\n{body}")
    comment(f"**Judge ({lib.model(STAGE)}): approve.** {v['summary']}\n\n{body}\n\n"
            + lib.costs_line(lib.model(STAGE), out["_cost"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
