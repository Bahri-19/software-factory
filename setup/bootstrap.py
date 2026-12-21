#!/usr/bin/env python3
"""Bootstrap a GitLab for the factory. Idempotent: run it again and it only fills what is missing.

Needs: a GitLab admin personal access token (scopes: api, admin_mode) in GITLAB_ROOT_TOKEN.
Optional: ANTHROPIC_API_KEY (stored as a masked CI variable), --register-runner.

Creates or reuses:
  people     requester (Reporter), approver (Maintainer), factory-bot (Developer); random passwords
  projects   <namespace>/factory (main protected: only Maintainers push and merge)
             <namespace>/factory-holdout (private; the hidden tests; only a scoped project token can read it)
  labels     state::draft|ready|in-progress|in-review|blocked|done|rejected, factory, factory::dry-run, factory::drill
  tokens     factory-bot PAT, holdout project token, impersonation tokens for requester and approver
  CI vars    FACTORY_BOT_TOKEN, HOLDOUT_TOKEN + HOLDOUT_PROJECT_ID (environment scope 'holdout' only),
             GITLAB_INTERNAL_URL, MLFLOW_INTERNAL_URI, ANTHROPIC_API_KEY
  local      $FCTL_TOKENS/{owner,requester,approver} for tools/fctl.py, $FCTL_TOKENS/passwords (all mode 600)
Never prints a token or password."""
import argparse, json, os, secrets, string, subprocess, sys, urllib.error, urllib.parse, urllib.request
from datetime import date, timedelta

LABELS = {"state::draft": "#999999", "state::ready": "#0075ca", "state::in-progress": "#fbca04",
          "state::in-review": "#d4c5f9", "state::blocked": "#d93f0b", "state::done": "#0e8a16",
          "state::rejected": "#b60205", "factory": "#6699cc", "factory::dry-run": "#6699cc",
          "factory::drill": "#6699cc"}
PEOPLE = {"requester": 20, "approver": 40, "factory-bot": 30}        # Reporter, Maintainer, Developer
EXPIRES = (date.today() + timedelta(days=180)).isoformat()


class GL:
    def __init__(self, url, token):
        self.api, self.token = url.rstrip("/") + "/api/v4", token

    def call(self, method, path, data=None, ok404=False):
        req = urllib.request.Request(self.api + path, json.dumps(data).encode() if data is not None else None,
                                     {"PRIVATE-TOKEN": self.token, "Content-Type": "application/json"}, method=method)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            if ok404 and e.code == 404:
                return None
            body = e.read()[:300].decode(errors="ignore")
            sys.exit(f"{method} {path.split('?')[0]} -> HTTP {e.code}: {body}")


def password():
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(20)) + "#7a"


def save(dirpath, name, value):
    os.makedirs(dirpath, mode=0o700, exist_ok=True)
    path = os.path.join(dirpath, name)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(value)


def user(gl, name, passwords):
    found = gl.call("GET", f"/users?username={name}")
    if found:
        print(f"user {name}: exists")
        return found[0]
    pw = password()
    passwords[name] = pw
    u = gl.call("POST", "/users", {"username": name, "name": name.replace("-", " ").title(),
                                   "email": f"{name}@factory.localhost", "password": pw,
                                   "skip_confirmation": True})
    print(f"user {name}: created")
    return u


def project(gl, namespace, name, description):
    path = urllib.parse.quote(f"{namespace}/{name}", safe="")
    p = gl.call("GET", f"/projects/{path}", ok404=True)
    if p:
        print(f"project {namespace}/{name}: exists")
        return p
    ns = gl.call("GET", f"/namespaces/{urllib.parse.quote(namespace, safe='')}")
    p = gl.call("POST", "/projects", {"name": name, "path": name, "namespace_id": ns["id"], "visibility": "private",
                                      "description": description, "initialize_with_readme": name.endswith("holdout")})
    print(f"project {namespace}/{name}: created")
    return p


def variable(gl, pid, key, value, masked=False, scope="*"):
    if value is None:
        return
    existing = gl.call("GET", f"/projects/{pid}/variables/{key}?filter[environment_scope]={scope}", ok404=True)
    body = {"key": key, "value": value, "masked": masked, "protected": False, "environment_scope": scope}
    if existing:
        gl.call("PUT", f"/projects/{pid}/variables/{key}?filter[environment_scope]={urllib.parse.quote(scope)}", body)
    else:
        gl.call("POST", f"/projects/{pid}/variables", body)
    print(f"CI variable {key} (scope {scope}{', masked' if masked else ''}): set")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gitlab", default=os.environ.get("GITLAB_URL", "http://127.0.0.1:8929"))
    ap.add_argument("--namespace", default="root")
    ap.add_argument("--project", default="factory")
    ap.add_argument("--internal-url", default="http://host.docker.internal:8929", help="how CI jobs reach GitLab")
    ap.add_argument("--mlflow", default="http://host.docker.internal:5001", help="how CI jobs reach MLflow")
    ap.add_argument("--tokens", default=os.path.expanduser(os.environ.get("FCTL_TOKENS", "~/.config/software-factory")))
    ap.add_argument("--register-runner", action="store_true", help="register the gitlab-runner container")
    ap.add_argument("--image", default="factory-base:2026.12-v2")
    a = ap.parse_args()

    root_token = os.environ.get("GITLAB_ROOT_TOKEN")
    if not root_token:
        sys.exit("set GITLAB_ROOT_TOKEN to an admin personal access token (scopes: api, admin_mode)")
    gl = GL(a.gitlab, root_token)
    passwords = {}

    users = {n: user(gl, n, passwords) for n in PEOPLE}
    factory = project(gl, a.namespace, a.project, "AI software factory: signed intent in, merged change out")
    holdout = project(gl, a.namespace, f"{a.project}-holdout", "Hidden holdout tests. The build stage never gets a token.")
    pid, hid = factory["id"], holdout["id"]

    members = {m["username"] for m in gl.call("GET", f"/projects/{pid}/members?per_page=100")}
    for n, level in PEOPLE.items():
        if n not in members:
            gl.call("POST", f"/projects/{pid}/members", {"user_id": users[n]["id"], "access_level": level})
            print(f"member {n}: added at level {level}")

    have = {l["name"] for l in gl.call("GET", f"/projects/{pid}/labels?per_page=100")}
    for name, color in LABELS.items():
        if name not in have:
            gl.call("POST", f"/projects/{pid}/labels", {"name": name, "color": color})
    print(f"labels: {len(LABELS)} present")

    if gl.call("GET", f"/projects/{pid}/protected_branches/main", ok404=True):
        gl.call("DELETE", f"/projects/{pid}/protected_branches/main")
    gl.call("POST", f"/projects/{pid}/protected_branches",
            {"name": "main", "push_access_level": 40, "merge_access_level": 40})
    print("main: protected (Maintainers push and merge; the factory-bot can open MRs, never merge)")

    bot = gl.call("POST", f"/users/{users['factory-bot']['id']}/personal_access_tokens",
                  {"name": "factory-bot-ci", "scopes": ["api", "read_repository", "write_repository"],
                   "expires_at": EXPIRES})
    variable(gl, pid, "FACTORY_BOT_TOKEN", bot["token"], masked=True)
    hold = gl.call("POST", f"/projects/{hid}/access_tokens",
                   {"name": "holdout-keeper", "scopes": ["api", "read_repository", "write_repository"],
                    "access_level": 40, "expires_at": EXPIRES})
    variable(gl, pid, "HOLDOUT_TOKEN", hold["token"], masked=True, scope="holdout")
    variable(gl, pid, "HOLDOUT_PROJECT_ID", str(hid), scope="holdout")
    variable(gl, pid, "GITLAB_INTERNAL_URL", a.internal_url)
    variable(gl, pid, "MLFLOW_INTERNAL_URI", a.mlflow)
    key = os.environ.get("ANTHROPIC_API_KEY")
    if key:
        variable(gl, pid, "ANTHROPIC_API_KEY", key, masked=True)
    else:
        print("ANTHROPIC_API_KEY not set: add it later as a masked CI variable (preflight checks it)")

    save(a.tokens, "owner", root_token)
    for n in ("requester", "approver"):
        t = gl.call("POST", f"/users/{users[n]['id']}/impersonation_tokens",
                    {"name": f"fctl-{n}", "scopes": ["api"], "expires_at": EXPIRES})
        save(a.tokens, n, t["token"])
    if passwords:
        save(a.tokens, "passwords", "".join(f"{n}={p}\n" for n, p in passwords.items()))
        print(f"new users' passwords: {os.path.join(a.tokens, 'passwords')} (mode 600)")
    print(f"fctl tokens: {a.tokens}/{{owner,requester,approver}} (mode 600), expire {EXPIRES}")

    if a.register_runner:
        r = gl.call("POST", "/user/runners", {"runner_type": "instance_type", "description": "factory-runner",
                                              "run_untagged": True})
        cmd = ["docker", "exec", "gitlab-runner", "gitlab-runner", "register", "--non-interactive",
               "--url", a.internal_url, "--clone-url", a.internal_url, "--token", r["token"],
               "--executor", "docker", "--docker-image", a.image, "--docker-pull-policy", "never",
               "--docker-volumes", "/cache", "--docker-extra-hosts", "host.docker.internal:host-gateway",
               "--name", "factory-runner"]
        done = subprocess.run(cmd, capture_output=True, text=True)
        print("runner: registered" if done.returncode == 0 else f"runner: registration failed ({done.stderr.strip()[-200:]})")

    print(f"\nnext: push this repo to {a.gitlab}/{a.namespace}/{a.project} (main), then `python3 tools/fctl.py run --dry`")


if __name__ == "__main__":
    main()
