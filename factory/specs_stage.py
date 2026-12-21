"""Specs. The test-writing model turns the signed intent into specs.md, an item manifest, VISIBLE acceptance tests
(committed to the branch, frozen) and HOLDOUT tests (moved to the hidden repo the builder can never read).
Gates: scope, manifest, specs shape, every requirement covered by a visible and a holdout test, all tests red."""
import glob, json, os, re, shutil, subprocess, sys
import lib, checks, item_manifest
from lib import block, comment

STAGE = "specs"


def red(path):
    r = subprocess.run(["python3", "-m", "pytest", path, "-q", "-p", "no:cacheprovider"],
                       capture_output=True, text=True, timeout=300)
    out = r.stdout + r.stderr
    return r.returncode != 0 and not re.search(r"\b\d+ passed\b", out), (out.strip().splitlines() or [""])[-1]


def test_funcs(files):
    return {p: re.findall(r"^def (test_\w+)", open(p, encoding="utf-8").read(), re.M) for p in files}


def main():
    lib.need_ticket(STAGE)
    prompt = lib.read(os.path.join(lib.FACTORY_DIR, "prompts", "specs.md"))
    lib.clone_ticket()
    iid = lib.ID
    intent = lib.read(f"adlc/{iid}/intent.md") or block(f"adlc/{iid}/intent.md is missing", STAGE)
    rids = checks.req_ids(intent) or block("no requirement ids in the intent", STAGE)
    visible_dir, holdout_dir = f"tests/acceptance/{iid}", f"holdout/{iid}"
    if lib.read(f"adlc/{iid}/specs.md") and glob.glob(f"{visible_dir}/*.py"):
        lib.skip("specs.md and the acceptance tests are already on the branch; they stay frozen")

    share = int(float(lib.cfg("holdout.share", 0.3)) * 100)
    task = (f"Ticket id: {iid}. Requirements: {', '.join(rids)}. Read adlc/{iid}/intent.md. Write "
            f"adlc/{iid}/manifest.json, adlc/{iid}/specs.md, the visible acceptance tests in {visible_dir}/ and the "
            f"holdout tests in {holdout_dir}/ (about {share}% of all your test functions, with different values "
            f"from the visible ones).")
    out = lib.agent(STAGE, prompt + "\n\n" + task, lib.writes(STAGE),
                    extra_tools=["Bash(python3 -m pytest *)", "Bash(python3 -m pytest:*)"])

    lib.scope_gate(STAGE, lib.writes(STAGE))
    try:
        pkg = item_manifest.load(iid)
    except ValueError as e:
        block(str(e), STAGE)
    if os.path.exists(pkg):
        block(f"package '{pkg}' already exists; the manifest must name a new package", STAGE)

    specs = lib.read(f"adlc/{iid}/specs.md") or block("specs.md was not written", STAGE)
    for section in ("## Requirements", "## Boundaries", "## Stories", "## Done when"):
        if section not in specs:
            block(f"specs.md has no '{section}' section", STAGE)
    if missing := [r for r in rids if not re.search(rf"\b{r}\b", specs)]:
        block("specs.md does not cover " + ", ".join(missing), STAGE)

    visible = sorted(glob.glob(f"{visible_dir}/**/*.py", recursive=True))
    holdout = sorted(glob.glob(f"{holdout_dir}/**/*.py", recursive=True))
    vf, hf = test_funcs(visible), test_funcs(holdout)
    for label, files, funcs in (("visible", visible, vf), ("holdout", holdout, hf)):
        if not files:
            block(f"no {label} tests were written", STAGE)
        texts = {p: lib.read(p) for p in files}
        if any(re.search(r"\b(skip|xfail|importorskip)\b", t) for t in texts.values()):
            block(f"{label} tests use skip or xfail", STAGE)
        if bad := [p for p, t in texts.items() if not re.search(rf"^\s*(from|import)\s+{pkg}\b", t, re.M)]:
            block(f"{label} tests do not import '{pkg}': " + ", ".join(bad[:3]), STAGE)
        names = [n for ns in funcs.values() for n in ns]
        if uncovered := [r for r in rids if not any(n.startswith(f"test_{r.lower()}_") for n in names)]:
            block(f"no {label} test for " + ", ".join(uncovered), STAGE)
    for label, path in (("visible", visible_dir), ("holdout", holdout_dir)):
        ok, summary = red(path)
        if not ok:
            block(f"{label} tests are not all red before the build: {summary}", STAGE)

    n_vis, n_hold = sum(map(len, vf.values())), sum(map(len, hf.values()))
    # The holdout leaves the branch before anything is committed. Only the hidden repo keeps it.
    try:
        lib.holdout_put({p: lib.read(p) for p in holdout}, f"holdout: {n_hold} hidden tests for ticket #{iid}")
    except lib.GitLabError as e:
        block(f"could not store the holdout tests: {e}", STAGE)
    shutil.rmtree("holdout", ignore_errors=True)
    lib.write_json(f"adlc/{iid}/holdout.json", {"tests": n_hold, "files": len(holdout),
                                                 "per_requirement": {r: sum(n.startswith(f"test_{r.lower()}_")
                                                                            for ns in hf.values() for n in ns)
                                                                     for r in rids}})
    lib.commit_push(f"specs: specs.md, {n_vis} visible tests frozen, {n_hold} holdout tests hidden, ticket #{iid}",
                    [f"adlc/{iid}", *visible])
    comment("\n".join([
        "**Specs stage: the contract is frozen.**", "",
        f"- `adlc/{iid}/specs.md`: {len(rids)} requirements, each with a done-when check",
        f"- Package for this item: `{pkg}`",
        f"- Visible acceptance tests: **{n_vis}** in `{visible_dir}/`, all red, frozen from now on",
        f"- Holdout tests: **{n_hold}**, stored in the hidden repo. The builder never sees them.",
        lib.costs_line(lib.model(STAGE), out["_cost"])]))
    print(f"specs committed: {len(rids)} requirements, {n_vis} visible + {n_hold} holdout red tests, package {pkg}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
