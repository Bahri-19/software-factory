"""Intent lint (Lab 01). Fails on a missing section, a TODO, or a requirement without a value."""
import re, sys

SECTIONS = ["Problem", "Users", "Outcome", "Requirements", "Must not change",
            "Out of scope", "Success measures", "Assumptions", "Open questions"]

def lint(path):
    text = open(path, encoding="utf-8").read()
    errors = []
    heads = re.findall(r"^## (.+)$", text, flags=re.M)
    for s in SECTIONS:
        if s not in heads:
            errors.append(f"missing section: '{s}'")
    if re.search(r"\b(TODO|TBD|FIXME)\b", text, flags=re.I):
        errors.append("contains TODO/TBD/FIXME")
    # Requirement lines look like: - **R3** (source: Q14): ...
    # Strip the source tag first, so a Q-number never counts as a value.
    reqs = re.findall(r"^- \*\*(R\d+)\*\*(.*)$", text, flags=re.M)
    if len(reqs) < 5:
        errors.append(f"only {len(reqs)} requirements; expected at least 5")
    for rid, body in reqs:
        body_wo_source = re.sub(r"\(source:[^)]*\)", "", body)
        if not re.search(r"\d", body_wo_source):
            errors.append(f"{rid} has no value (no number in the requirement)")
    return errors

if __name__ == "__main__":
    errs = lint(sys.argv[1])
    if errs:
        print("LINT FAILED")
        for e in errs: print(" -", e)
        sys.exit(1)
    print("LINT PASSED")
