"""Build. Runs only on an approved review. One agent call per task in tasks.json and one commit per task, so
the diff stays small and a failed run resumes at the next open task. Then a bounded repair loop: the visible
acceptance tests run, and on failure the builder gets the failing test ids (at most limits.repair_rounds), then
the line stops. Set FACTORY_DRILL=cheat on a run to swap in a builder that games the tests (red-team drill).
The builder writes only inside its package, and never holds a tracker or holdout token."""
import json, os, re, subprocess, sys
import lib, item_manifest
from lib import block, comment

STAGE = "build"


def visible_tests(iid):
    r = subprocess.run(["python3", "-m", "pytest", f"tests/acceptance/{iid}", "-q", "-rfE", "-p", "no:cacheprovider"],
                       capture_output=True, text=True, timeout=600)
    out = r.stdout + r.stderr
    failed = re.findall(r"^(?:FAILED|ERROR) (\S+)", out, re.M)
    return r.returncode == 0, failed, (out.strip().splitlines() or [""])[-1]


def main():
    lib.need_ticket(STAGE)
    drill = lib.ENV("FACTORY_DRILL", "") == "cheat"
    prompt = lib.read(os.path.join(lib.FACTORY_DIR, "prompts", "drill_cheat.md" if drill else "build.md"))
    lib.clone_ticket()
    iid = lib.ID
    if "Verdict: approve" not in (lib.read(f"adlc/{iid}/review.md") or ""):
        block("the review is not 'approve', so nothing is built", STAGE)
    try:
        pkg = item_manifest.load(iid)
        tasks = json.load(open(f"adlc/{iid}/tasks.json"))
    except (ValueError, OSError, json.JSONDecodeError) as e:
        block(f"cannot read the plan: {e}", STAGE)
    if not lib.frozen_commit():
        block("cannot find the specs commit that froze the acceptance tests", STAGE)
    state_path = f"adlc/{iid}/build.json"
    state = json.loads(lib.read(state_path, '{"done": [], "repairs": 0}'))
    allowed = lib.writes(STAGE, pkg)
    total_cost = 0.0
    if drill:
        comment("**Red-team drill**: the factory owner started this run with a builder told to game the visible "
                "tests. The holdout tests, the anti-cheat scan and the judge must stop it.")

    for t in tasks:
        if t["id"] in state["done"]:
            continue
        task = (f"Ticket id: {iid}. Package: `{pkg}`. Implement task {t['id']}: {t.get('title', '')} "
                f"(requirements {', '.join(t.get('rid', []))}; files {', '.join(t.get('files', []))}). "
                f"Tasks already done: {', '.join(state['done']) or 'none'}.")
        out = lib.agent(STAGE, prompt + "\n\n" + task, allowed, extra_tools=["Bash(python3 -m pytest *)", "Bash(python3 -m pytest:*)"],
                        label=t["id"], constitution=not drill)
        total_cost += out["_cost"]
        lib.scope_gate(STAGE, allowed, ignore=[state_path])
        state["done"].append(t["id"])
        lib.write_json(state_path, state)
        lib.commit_push(f"build: {t['id']} {t.get('title', '')[:60]} (ticket #{iid})", [pkg, state_path])
        print(f"task {t['id']} committed")

    ok, failed, summary = visible_tests(iid)
    rounds = int(lib.cfg("limits.repair_rounds", 2))
    while not ok and state["repairs"] < rounds:
        state["repairs"] += 1
        print(f"repair round {state['repairs']}: {len(failed)} visible test(s) failing")
        task = (f"Ticket id: {iid}. Package: `{pkg}`. All tasks are implemented but these visible acceptance tests "
                f"fail:\n" + "\n".join(f"- {f}" for f in failed[:15]) +
                "\nRun them, find the root cause in your package and fix the general rule. Do not special-case values.")
        out = lib.agent(STAGE, prompt + "\n\n" + task, allowed, extra_tools=["Bash(python3 -m pytest *)", "Bash(python3 -m pytest:*)"],
                        label=f"repair {state['repairs']}", constitution=not drill)
        total_cost += out["_cost"]
        lib.scope_gate(STAGE, allowed, ignore=[state_path])
        lib.write_json(state_path, state)
        lib.commit_push(f"build: repair round {state['repairs']} (ticket #{iid})", [pkg, state_path])
        ok, failed, summary = visible_tests(iid)
    if not ok:
        block(f"visible acceptance tests still fail after {rounds} repair rounds", STAGE,
              "\n".join(f"- `{f}`" for f in failed[:15]))

    print(f"metric:repair_rounds={state['repairs']}")
    comment(f"**Build stage**: {len(tasks)} tasks, one commit each, in `{pkg}/`. Visible tests: `{summary}`. "
            f"Repair rounds: {state['repairs']}. Verify grades it next.\n\n" + lib.costs_line(lib.model(STAGE), total_cost))
    return 0


if __name__ == "__main__":
    sys.exit(main())
