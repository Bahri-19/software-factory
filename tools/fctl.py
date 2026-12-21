#!/usr/bin/env python3
"""fctl: drive the factory as its three people from a terminal. Never prints a token.
Tokens: one file per person in $FCTL_TOKENS (default ~/.config/software-factory), mode 600:
  owner (admin or maintainer PAT), requester, approver. setup/bootstrap.py writes them.
Env: GITLAB_URL (default http://127.0.0.1:8929), FACTORY_PROJECT (default root/factory).

  fctl.py file  <intent.md>        requester files a draft ticket whose body is the intent
  fctl.py sign  <iid>              requester signs: draft -> ready (human decision 1)
  fctl.py run   [ref] [--drill] [--dry]   factory owner starts the line; --drill = red-team run with a cheating
                                   builder; --dry = $0 end-to-end test with a deterministic stand-in model
  fctl.py watch <pipeline>         prints job states until the pipeline ends
  fctl.py ticket <iid>             state + the factory's comments
  fctl.py merge <mr>               approver merges (human decision 2)
  fctl.py reject <mr> <reason>     approver rejects with the reason as the last comment"""
import json, os, re, sys, time, urllib.error, urllib.parse, urllib.request

G = (os.environ.get("GITLAB_URL", "http://127.0.0.1:8929").rstrip("/") + "/api/v4/projects/"
     + urllib.parse.quote(os.environ.get("FACTORY_PROJECT", "root/factory"), safe=""))
CFG = os.path.expanduser(os.environ.get("FCTL_TOKENS", "~/.config/software-factory"))


def tok(who):
    return open(os.path.join(CFG, who)).read().strip()


def api(who, method, path, data=None):
    req = urllib.request.Request(G + path, json.dumps(data).encode() if data is not None else None,
                                 {"PRIVATE-TOKEN": tok(who), "Content-Type": "application/json"}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        sys.exit(f"{method} {path} -> HTTP {e.code}: {e.read()[:300].decode(errors='ignore')}")


def settle(mr, state):
    """The ticket follows the decision: done after a merge, rejected after a reject."""
    found = re.search(r"Closes #(\d+)", mr.get("description") or "")
    if not found:
        return
    iid = found.group(1)
    labels = [l for l in api("owner", "GET", f"/issues/{iid}")["labels"] if l.startswith("state::")]
    api("approver", "PUT", f"/issues/{iid}", {"add_labels": f"state::{state}", "remove_labels": ",".join(labels),
                                             "state_event": "close"})
    print(f"ticket #{iid} -> state::{state}, closed")


def main(argv):
    cmd, args = argv[0], argv[1:]
    if cmd == "file":
        body = open(args[0], encoding="utf-8").read()
        title = re.search(r"^# Intent:\s*(.+)$", body, re.M).group(1).strip()
        i = api("requester", "POST", "/issues", {"title": title, "description": body, "labels": "state::draft"})
        print(f"ticket #{i['iid']} filed as draft by requester: {i['web_url']}")
    elif cmd == "sign":
        i = api("requester", "PUT", f"/issues/{args[0]}", {"add_labels": "state::ready", "remove_labels": "state::draft,state::blocked"})
        print(f"ticket #{i['iid']} signed by requester: {i['labels']}")
    elif cmd == "run":
        ref = next((a for a in args if not a.startswith("--")), "main")
        variables = [{"key": "FACTORY_DRILL", "value": "cheat"}] if "--drill" in args else []
        variables += [{"key": "FACTORY_DRY_RUN", "value": "1"}] if "--dry" in args else []
        body = {"ref": ref, "variables": variables}
        p = api("owner", "POST", "/pipeline", body)
        print(f"pipeline {p['id']} started: {p['web_url']}")
    elif cmd == "watch":
        seen = {}
        while True:
            jobs = api("owner", "GET", f"/pipelines/{args[0]}/jobs?per_page=50")
            for j in sorted(jobs, key=lambda j: j["id"]):
                if seen.get(j["name"]) != j["status"]:
                    seen[j["name"]] = j["status"]
                    print(f"{time.strftime('%H:%M:%S')} {j['stage']:>14} {j['name']:<15} {j['status']}"
                          + (f" ({j['duration']:.0f}s)" if j.get("duration") else ""), flush=True)
            p = api("owner", "GET", f"/pipelines/{args[0]}")
            if p["status"] in ("success", "failed", "canceled", "skipped"):
                print(f"pipeline {args[0]}: {p['status']}")
                return 0 if p["status"] == "success" else 1
            time.sleep(10)
    elif cmd == "ticket":
        i = api("owner", "GET", f"/issues/{args[0]}")
        print(f"#{i['iid']} {i['title']} {i['labels']}")
        for n in reversed(api("owner", "GET", f"/issues/{args[0]}/notes?per_page=50&sort=desc")):
            if not n["system"]:
                print(f"\n--- {n['author']['username']} {n['created_at'][:19]}\n{n['body'][:1500]}")
    elif cmd == "merge":
        m = api("approver", "PUT", f"/merge_requests/{args[0]}/merge", {})
        print(f"!{m['iid']} {m['state']} by approver")
        settle(m, "done")
    elif cmd == "reject":
        api("approver", "POST", f"/merge_requests/{args[0]}/notes", {"body": f"Rejected: {' '.join(args[1:])}"})
        m = api("approver", "PUT", f"/merge_requests/{args[0]}", {"state_event": "close"})
        print(f"!{m['iid']} {m['state']} by approver")
        settle(m, "rejected")
    else:
        print(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or ["help"]))
