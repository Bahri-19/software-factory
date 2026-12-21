"""PreToolUse hook: an agent write must land inside its stage's allowed paths and never on a protected path.
Exit 2 refuses the tool call and tells the agent why. The scope gates after the call remain the final authority;
this stops the attempt at the moment it happens."""
import fnmatch, json, os, sys


def matches(path, patterns):
    return any(fnmatch.fnmatch(path, p) or (p.endswith("/**") and path.startswith(p[:-3] + "/")) for p in patterns)


def verdict(event, allowed, protected):
    tin = event.get("tool_input") or {}
    target = tin.get("file_path") or tin.get("notebook_path") or ""
    if not target:
        return None
    cwd = os.path.realpath(event.get("cwd") or os.getcwd())
    rel = os.path.relpath(os.path.realpath(os.path.join(cwd, target)), cwd)
    if rel.startswith(".."):
        return f"{target} is outside the ticket checkout"
    if matches(rel, protected):
        return f"{rel} is a protected path (the factory, CI and test runner config)"
    if not matches(rel, allowed):
        return f"{rel} is outside this stage's scope ({', '.join(allowed)})"
    return None


def main():
    allowed = [p for p in os.environ.get("FACTORY_ALLOWED_WRITES", "").splitlines() if p]
    protected = [p for p in os.environ.get("FACTORY_PROTECTED", "").splitlines() if p]
    reason = verdict(json.load(sys.stdin), allowed, protected)
    if reason is None:
        return 0
    print(f"factory: write refused. {reason}. If the task cannot be done inside your scope, "
          f"stop and answer 'FLAG_FOR_HUMAN: <reason>'.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
