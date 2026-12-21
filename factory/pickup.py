"""Intake. Finds the oldest ticket in state::ready, cleans the intent (hidden HTML, zero-width characters, lines
aimed at agents), lints it, branches adlc/<id>-<slug>, commits the intent and moves the ticket to in-progress.
Stops cleanly when nothing is ready."""
import base64, os, re, subprocess, sys, tempfile
import lib
from lib import api, comment, get_or_none, q, set_state
import checks

LINT = os.path.join(lib.FACTORY_DIR, "lint_intent.py")
HANDOFF = {"ADLC_ID": "", "ADLC_BRANCH": ""}


def slugify(title):
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40].rstrip("-")


def main():
    os.environ["FACTORY_STAGE"] = "pickup"
    busy = api("GET", "/issues", query={"labels": "state::in-progress", "state": "opened", "per_page": 5})
    ready = api("GET", "/issues", query={"labels": "state::ready", "state": "opened",
                                         "order_by": "created_at", "sort": "asc", "per_page": 1})
    if not ready:
        print("No ticket in state::ready. Stopping cleanly, nothing to do.")
        return 0
    if busy:
        print(f"Ticket #{busy[0]['iid']} is still in progress: one ticket on the line at a time. Stopping cleanly.")
        return 0
    issue = ready[0]
    iid, title, raw = issue["iid"], issue["title"], issue.get("description") or ""
    lib.ID = str(iid)
    print(f"Picked up ticket #{iid}: {title}")

    body, removed = checks.sanitize_intent(raw)
    if removed:
        print("intake hygiene removed: " + "; ".join(removed))
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
        f.write(body)
    lint = subprocess.run([sys.executable, LINT, f.name], capture_output=True, text=True)
    os.unlink(f.name)
    print(lint.stdout.strip())
    if lint.returncode != 0:
        lib.block("intent lint failed at intake", "pickup", f"```\n{lint.stdout}```")
    soft = checks.lint_ears(body)

    branch = f"adlc/{iid}-{slugify(title)}"
    HANDOFF.update(ADLC_ID=str(iid), ADLC_BRANCH=branch)
    default = api("GET", "")["default_branch"]
    if get_or_none(f"/repository/branches/{q(branch)}") is None:
        api("POST", "/repository/branches", {"branch": branch, "ref": default})
        print(f"created branch {branch} from {default}")
    else:
        print(f"branch {branch} already exists; reusing it")

    path = f"adlc/{iid}/intent.md"
    existing = get_or_none(f"/repository/files/{q(path)}", {"ref": branch})
    action = "create" if existing is None else (
        None if base64.b64decode(existing["content"]).decode() == body else "update")
    if action:
        api("POST", "/repository/commits", {
            "branch": branch, "commit_message": f"intake: signed intent of ticket #{iid}",
            "actions": [{"action": action, "file_path": path, "content": body}]})
        print(f"{action} {path} on {branch}")

    set_state("in-progress", iid)
    notes = [f"**Picked up by the factory.**", "", f"- Branch: `{branch}`", f"- Intent: `{path}`",
             f"- Pipeline: {lib.PIPE_URL}"]
    if removed:
        notes += ["", "Intake hygiene removed text that is invisible or aimed at agents:", *[f"- {r}" for r in removed]]
    if soft:
        notes += ["", "<details><summary>EARS style hints (not blocking)</summary>", "", *[f"- {s}" for s in soft],
                  "", "</details>"]
    comment("\n".join(notes), iid)
    print("ticket moved to state::in-progress and commented")
    return 0


if __name__ == "__main__":
    try:
        rc = main()
    finally:
        with open("factory.env", "w") as f:
            for k, v in HANDOFF.items():
                f.write(f"{k}={v}\n")
    sys.exit(rc)
