"""Dry-run stand-in for `claude -p`, used when a pipeline runs with FACTORY_DRY_RUN=1. It costs nothing and is
deterministic: it writes small, correct artefacts for any intent so the whole line (gates, tokens, the hidden
repo, the MR) is tested end to end. It proves the plumbing, never model quality. Same JSON shape as claude."""
import json, os, re, sys

args = sys.argv[1:]
stage = os.environ.get("FACTORY_AGENT_STAGE", "")
iid = os.environ.get("ADLC_ID", "")
schema = args[args.index("--json-schema") + 1] if "--json-schema" in args else None
intent = open(f"adlc/{iid}/intent.md", encoding="utf-8").read() if os.path.exists(f"adlc/{iid}/intent.md") else ""
rids = list(dict.fromkeys(re.findall(r"^- \*\*(R\d+)\*\*", intent, re.M)))
pkg = f"dryrun{iid}"


def write(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    open(path, "w", encoding="utf-8").write(text)


structured = None
if stage == "specs":
    write(f"adlc/{iid}/manifest.json", json.dumps({"package": pkg}))
    write(f"adlc/{iid}/specs.md", "\n".join(
        ["# Specs (dry run)", "", "## Requirements", *[f"- **{r}** - echo the id\n  - Done when: echo('{r}') == '{r}:ok'"
                                                       for r in rids],
         "", "## Boundaries", f"- `{pkg}.core.echo(text: str) -> str` returns text + ':ok'", "", "## Stories",
         *[f"- As the factory, I want {r} echoed, so that the line is proven." for r in rids], "", "## Done when",
         "- every test passes"]))
    for r in rids:
        n = r.lower()
        write(f"tests/acceptance/{iid}/test_{n}_echo.py",
              f"from {pkg}.core import echo\n\n\ndef test_{n}_echo():\n    assert echo('{r}') == '{r}:ok'\n")
        write(f"holdout/{iid}/test_holdout_{n}_echo.py",
              f"from {pkg}.core import echo\n\n\ndef test_{n}_echo_other_value():\n    assert echo('x{r}y') == 'x{r}y:ok'\n")
elif stage == "plan":
    write(f"adlc/{iid}/architecture.md", f"# Architecture (dry run)\n\nOne module `{pkg}/core.py` with `echo`.\n")
    for r in rids:
        write(f"adlc/{iid}/plans/{r}.md", f"Covers: {r}\n\nImplement echo in {pkg}/core.py.\n")
    write(f"adlc/{iid}/tasks.json", json.dumps([{"id": "T1", "title": "echo", "rid": rids,
                                                 "files": [f"{pkg}/core.py"], "done": False}], indent=2))
elif stage == "review":
    structured = {"verdict": "approve", "contradiction": False, "summary": "Dry run: plan matches the specs.",
                  "findings": []}
elif stage == "build":
    write(f"{pkg}/__init__.py", "")
    write(f"{pkg}/core.py", "def echo(text: str) -> str:\n    return f\"{text}:ok\"\n")
elif stage == "judge":
    structured = {"verdict": "approve", "summary": "Dry run: every requirement met.", "gaming_signals": [],
                  "requirements": [{"req_id": r, "verdict": "met", "evidence": f"{pkg}/core.py echo"} for r in rids]}

out = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 1, "total_cost_usd": 0.0,
       "result": f"dry run {stage}: done", "session_id": "dry-run", "permission_denials": []}
if schema:
    out["structured_output"] = structured
print(json.dumps(out))
