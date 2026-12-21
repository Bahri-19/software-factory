"""Plan, analyze and review. Usage: plan_review_stage.py plan|analyze|review
plan:    the planning model writes architecture.md, one plan per requirement and tasks.json. No code.
analyze: deterministic traceability intent <-> specs <-> tasks <-> visible tests <-> holdout counts. No model.
review:  a different model returns a JSON verdict. On 'revise' the planner gets the findings and replans, then the
         reviewer looks again, at most limits.review_rounds times. A contradiction in the intent stops at once:
         replanning cannot fix what the requester signed."""
import json, os, sys
import lib, checks, item_manifest
from lib import block, comment

REVIEW_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["verdict", "contradiction", "findings", "summary"],
    "properties": {
        "verdict": {"type": "string", "enum": ["approve", "revise"]},
        "contradiction": {"type": "boolean"},
        "summary": {"type": "string"},
        "findings": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["req_id", "severity", "text"],
            "properties": {"req_id": {"type": "string", "pattern": "^R[0-9]+$"},
                           "severity": {"type": "string", "enum": ["blocking", "minor"]},
                           "text": {"type": "string"}}}}}}


def prompt(name):
    return lib.read(os.path.join(lib.FACTORY_DIR, "prompts", f"{name}.md"))


def plan_files_ok(rids):
    iid = lib.ID
    if not os.path.exists(f"adlc/{iid}/architecture.md"):
        return "architecture.md was not written"
    for r in rids:
        if not (lib.read(f"adlc/{iid}/plans/{r}.md") or "").startswith(f"Covers: {r}"):
            return f"no plan for {r} (adlc/{iid}/plans/{r}.md starting with 'Covers: {r}')"
    try:
        tasks = json.load(open(f"adlc/{iid}/tasks.json"))
    except (OSError, json.JSONDecodeError):
        return "tasks.json is missing or not valid JSON"
    if not isinstance(tasks, list) or not tasks or any(not isinstance(t, dict) or "id" not in t for t in tasks):
        return "tasks.json must be a non-empty list of tasks with ids"
    return None


def run_plan(rids, findings=None, round_no=0):
    iid = lib.ID
    task = (f"Ticket id: {iid}. Requirements: {', '.join(rids)}. Package: {item_manifest.load(iid)}. "
            f"Write adlc/{iid}/architecture.md, adlc/{iid}/plans/<Rn>.md for each requirement and adlc/{iid}/tasks.json.")
    if findings:
        task += "\n\nReview findings to resolve:\n" + "\n".join(f"- {f['req_id']} ({f['severity']}): {f['text']}"
                                                             for f in findings)
    out = lib.agent("plan", prompt("plan") + "\n\n" + task, lib.writes("plan"), label=f"plan r{round_no}")
    lib.scope_gate("plan", lib.writes("plan"))
    if err := plan_files_ok(rids):
        block(err, "plan")
    return out


def holdout_counts():
    h = json.loads(lib.read(f"adlc/{lib.ID}/holdout.json", "{}"))
    return h.get("per_requirement") or None


def analyze_or_block(stage):
    problems = checks.analyze(lib.ID, ".", holdout_counts())
    if problems:
        block("traceability broken: intent, specs, tasks and tests disagree", stage,
              "\n".join(f"- {p}" for p in problems[:15]))
    return problems


def render_review(v, round_no):
    lines = [f"# Review of ticket #{lib.ID}", "", f"Verdict: {v['verdict']}", f"Round: {round_no}",
             f"Reviewer model: {lib.model('review')} (planner: {lib.model('plan')})", "", v["summary"], "",
             "## Findings"]
    lines += [f"- {f['req_id']} ({f['severity']}): {f['text']}" for f in v["findings"]] or ["- none"]
    return "\n".join(lines) + "\n"


def main():
    stage = sys.argv[1] if len(sys.argv) > 1 else ""
    if stage not in ("plan", "analyze", "review"):
        raise SystemExit("usage: plan_review_stage.py plan|analyze|review")
    lib.need_ticket(stage)
    if lib.model("plan") == lib.model("review"):
        block("the planner and the reviewer must be different models", stage)
    lib.clone_ticket()
    iid = lib.ID
    rids = checks.req_ids(lib.read(f"adlc/{iid}/intent.md", ""))
    try:
        item_manifest.load(iid)
    except ValueError as e:
        block(f"{e}; the specs stage writes the manifest", stage)

    if stage == "plan":
        if plan_files_ok(rids) is None:
            lib.skip("the plan is already on the branch; it stays fixed")
        out = run_plan(rids)
        lib.commit_push(f"plan: architecture, {len(rids)} plans and tasks.json for ticket #{iid}", [f"adlc/{iid}"])
        n = len(json.load(open(f"adlc/{iid}/tasks.json")))
        comment(f"**Plan stage** committed `architecture.md`, {len(rids)} plans and `tasks.json` ({n} tasks).\n\n"
                + lib.costs_line(lib.model("plan"), out["_cost"]))
        return 0

    if stage == "analyze":
        analyze_or_block(stage)
        print(f"analyze: {len(rids)} requirements traced intent -> specs -> tasks -> visible tests -> holdout. Consistent.")
        comment(f"**Analyze stage**: all {len(rids)} requirements trace from the intent through specs, tasks, visible "
                f"tests and holdout tests. No orphans.")
        return 0

    if (lib.read(f"adlc/{iid}/review.md") or "").find("Verdict: approve") >= 0:
        lib.skip("an approved review is already on the branch")
    rounds = int(lib.cfg("limits.review_rounds", 2))
    for round_no in range(1, rounds + 2):
        task = (f"Ticket id: {iid}. Requirements: {', '.join(rids)}. Review the plan in adlc/{iid}/ against the "
                f"intent and the specs. Answer with the structured verdict.")
        out = lib.agent("review", prompt("review") + "\n\n" + task, [], schema=REVIEW_SCHEMA, label=f"review r{round_no}")
        v = out.get("structured_output")
        if not isinstance(v, dict):
            block("the reviewer returned no structured verdict", stage)
        known = set(rids)
        if bad := [f for f in v["findings"] if f["req_id"] not in known]:
            block(f"a finding cites an unknown requirement: {bad[0]['req_id']}", stage)
        blocking = [f for f in v["findings"] if f["severity"] == "blocking"]
        if v["verdict"] == "revise" and not blocking:
            v["verdict"] = "approve"     # a revise without one blocking finding is an opinion, not a stop
        lib.write_json(f"adlc/{iid}/review.json", {**v, "round": round_no, "model": lib.model("review")})
        open(f"adlc/{iid}/review.md", "w").write(render_review(v, round_no))
        lib.commit_push(f"review: round {round_no} verdict '{v['verdict']}' for ticket #{iid}", [f"adlc/{iid}"])
        print(f"review round {round_no}: verdict={v['verdict']} blocking={len(blocking)} contradiction={v['contradiction']}")
        body = "\n".join(f"- **{f['req_id']}** ({f['severity']}): {f['text']}" for f in v["findings"]) or "- none"
        if v["verdict"] == "approve":
            comment(f"**Review round {round_no}: approve.**\n\n{v['summary']}\n\n{body}\n\n"
                    + lib.costs_line(lib.model("review"), out["_cost"]))
            return 0
        if v["contradiction"]:
            ids = sorted({f["req_id"] for f in blocking})
            block(f"the intent contradicts itself ({', '.join(ids)}). Replanning cannot fix a signed intent; "
                  f"the requester must change it and sign again", stage, f"{v['summary']}\n\n{body}")
        if round_no > rounds:
            block(f"review still says revise after {rounds} replanning rounds", stage, body)
        comment(f"**Review round {round_no}: revise.** The planner gets the findings and replans.\n\n{body}")
        run_plan(rids, blocking, round_no)
        analyze_or_block(stage)
        lib.commit_push(f"plan: revised for review round {round_no}, ticket #{iid}", [f"adlc/{iid}"])
    return 1


if __name__ == "__main__":
    sys.exit(main())
