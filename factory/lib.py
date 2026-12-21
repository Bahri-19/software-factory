"""Shared plumbing for every factory stage: config, GitLab API, the ticket clone, hardened agent calls, budgets,
ticket state, the hidden holdout repo. Stages stay short and read like the line they run. Never prints secrets."""
import base64, fnmatch, glob, json, os, re, shutil, subprocess, sys, tempfile, urllib.error, urllib.parse, urllib.request

FACTORY_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, FACTORY_DIR)

try:
    import yaml
    CFG = yaml.safe_load(open(os.path.join(FACTORY_DIR, "factory.yaml"), encoding="utf-8"))
except ImportError:                                   # host self-tests without pyyaml
    CFG = {}

ENV = os.environ.get
GITLAB = (ENV("GITLAB_INTERNAL_URL") or ENV("GITLAB_URL") or "http://host.docker.internal:8929").rstrip("/")
API = GITLAB + "/api/v4"
PROJECT = ENV("CI_PROJECT_ID", "3")
TOKEN = ENV("FACTORY_BOT_TOKEN", "")
PIPE_URL = ENV("CI_PIPELINE_URL", "")
ID = ENV("ADLC_ID", "")
BRANCH = ENV("ADLC_BRANCH", "")
STATES = ("draft", "ready", "in-progress", "in-review", "blocked", "done", "rejected")

if not ID and os.path.exists("factory.env"):           # pickup hands the ticket over in this dotenv file
    _env = dict(l.strip().split("=", 1) for l in open("factory.env") if "=" in l)
    ID, BRANCH = _env.get("ADLC_ID", ""), _env.get("ADLC_BRANCH", "")


def cfg(path, default=None):
    node = CFG
    for k in path.split("."):
        if not isinstance(node, dict) or k not in node:
            return default
        node = node[k]
    return node


def model(stage):
    return ENV(f"{stage.upper()}_MODEL") or cfg(f"models.{stage}", "")


class GitLabError(Exception):
    pass


def http(method, url, data=None, headers=None, timeout=30):
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, body, {"Content-Type": "application/json", **(headers or {})}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raise GitLabError(f"{method} {url.split('?')[0].replace(GITLAB, '')} -> HTTP {e.code}") from None


def api(method, path, data=None, query=None, project=None, token=None):
    url = f"{API}/projects/{project or PROJECT}{path}"
    if query:
        url += "?" + urllib.parse.urlencode(query)
    return http(method, url, data, {"PRIVATE-TOKEN": token or TOKEN})


def get_or_none(path, query=None, **kw):
    try:
        return api("GET", path, query=query, **kw)
    except GitLabError as e:
        if "HTTP 404" in str(e):
            return None
        raise


def q(s):
    return urllib.parse.quote(s, safe="")


# ---------- ticket state and voice ----------

def comment(body, iid=None):
    try:
        api("POST", f"/issues/{iid or ID}/notes", {"body": body})
    except GitLabError as e:
        print(f"could not comment on the ticket: {e}")


def set_state(new, iid=None):
    """Exactly one state::* label at a time."""
    iid = iid or ID
    issue = api("GET", f"/issues/{iid}")
    old = [l for l in issue["labels"] if l.startswith("state::") and l != f"state::{new}"]
    api("PUT", f"/issues/{iid}", {"add_labels": f"state::{new}", "remove_labels": ",".join(old)})


def block(reason, stage=None, details=""):
    """Andon: stop the line, say why on the ticket, fail the job."""
    stage = stage or ENV("FACTORY_STAGE", "factory")
    print(f"BLOCKED: {reason}")
    try:
        set_state("blocked")
    except GitLabError as e:
        print(f"could not move the ticket: {e}")
    comment(f"**Line stopped at `{stage}`**: {reason}\n\n{details}\n\nPipeline: {PIPE_URL}".strip())
    sys.exit(1)


def skip(msg):
    print(f"{msg} (skipped)")
    sys.exit(0)


def need_ticket(stage):
    os.environ["FACTORY_STAGE"] = stage
    if not ID:
        skip(f"No ticket picked up in this pipeline; {stage} has nothing to do")


# ---------- git: every stage works in its own clone, the factory checkout stays pristine ----------

def _auth_header(token=None):
    return "Authorization: Basic " + base64.b64encode(f"oauth2:{token or TOKEN}".encode()).decode()


def repo_url(path=None):
    return f"{GITLAB}/{path or ENV('CI_PROJECT_PATH', 'root/factory')}.git"


def git(*args, cwd=None, check=True, token=None):
    r = subprocess.run(["git", "-c", f"http.extraHeader={_auth_header(token)}", *args],
                       capture_output=True, text=True, cwd=cwd)
    if check and r.returncode != 0:
        raise SystemExit(f"git {args[0]} failed: {r.stderr.strip()[:300]}")
    return r.stdout


def clone_ticket():
    """Fresh clone of the ticket branch under .ticket/ and chdir into it. Returns the path."""
    base = os.path.join(ENV("CI_PROJECT_DIR", os.getcwd()), ".ticket")
    shutil.rmtree(base, ignore_errors=True)
    git("clone", "--quiet", "--branch", BRANCH, repo_url(), base)
    git("config", "user.name", "factory-bot", cwd=base)
    git("config", "user.email", "factory-bot@gitlab.localhost", cwd=base)
    os.chdir(base)
    return base


def changed_files():
    clean_caches()
    return [l[3:].strip('"') for l in git("status", "--porcelain", "-uall").splitlines() if l]


def clean_caches():
    for d in glob.glob("**/__pycache__", recursive=True) + glob.glob("**/.pytest_cache", recursive=True):
        shutil.rmtree(d, ignore_errors=True)
    for f in (".coverage",):
        if os.path.exists(f):
            os.remove(f)


def commit_push(message, paths):
    git("add", "--", *paths)
    if not git("diff", "--cached", "--name-only").strip():
        return False
    git("commit", "-q", "-m", message)
    git("push", "--quiet", repo_url(), f"HEAD:{BRANCH}")
    return True


def frozen_commit():
    """The specs commit that froze this ticket's acceptance tests."""
    sha = git("log", "--format=%H", "--grep=^specs: ", f"--grep=ticket #{ID}$", "--all-match", "-n", "1").strip()
    if not sha:   # v1 commit message
        sha = git("log", "--format=%H", "--grep=specs.md and", f"--grep=ticket #{ID}$", "--all-match", "-n", "1").strip()
    return sha


def matches(path, patterns):
    return any(fnmatch.fnmatch(path, p) or path.startswith(p.rstrip("*").rstrip("/") + "/") and p.endswith("/**")
               for p in patterns)


def writes(stage, package=""):
    return [p.format(id=ID, package=package) for p in cfg(f"stages.{stage}.writes", [])]


def scope_gate(stage, allowed, ignore=()):
    files = changed_files()
    outside = [p for p in files if not matches(p, allowed) and not matches(p, ignore)]
    if outside:
        block(f"agent wrote outside its scope ({', '.join(allowed)})", stage, "\n".join(f"- `{p}`" for p in outside[:10]))
    return files


# ---------- budgets ----------

def ledger_cost():
    path = f"adlc/{ID}/ledger.jsonl"
    if not os.path.exists(path):
        return 0.0
    return round(sum(json.loads(l).get("cost_usd", 0) for l in open(path) if l.strip()), 4)


SPENT_THIS_JOB = [0.0]


def budget_guard(stage):
    cap = float(cfg("budgets.per_ticket_usd", 10))
    spent = ledger_cost() + SPENT_THIS_JOB[0]
    if spent >= cap:
        block(f"ticket budget spent: ${spent:.2f} of ${cap:.2f}", stage)
    return min(float(cfg("budgets.per_call_usd", 1.5)), cap - spent)


# ---------- the agent, hardened ----------

def _settings(allowed):
    """Per-call settings: deny protected paths and gate every write with the PreToolUse hook."""
    deny = [f"{t}({p})" for p in cfg("protected_paths", []) for t in ("Edit", "Write")]
    hook = f"python3 {os.path.join(FACTORY_DIR, 'hooks', 'protect.py')}"
    s = {"permissions": {"deny": deny},
         "hooks": {"PreToolUse": [{"matcher": "Write|Edit|MultiEdit|NotebookEdit",
                                    "hooks": [{"type": "command", "command": hook}]}]}}
    fd, path = tempfile.mkstemp(suffix=".json", prefix="factory-settings-")
    with os.fdopen(fd, "w") as f:
        json.dump(s, f)
    return path


def agent(stage, prompt, allowed_writes, extra_tools=(), schema=None, model_name=None, label=None, constitution=True):
    """One headless agent call. Returns the parsed result dict. Cost is printed as cost=$x for the ledger."""
    budget = budget_guard(stage)
    m = model_name or model(stage)
    tools = ["Read", "Glob", "Grep", *[f"Edit({p})" for p in allowed_writes],
             *[f"Write({p})" for p in allowed_writes], *extra_tools]
    settings = _settings(allowed_writes)
    cmd = ["claude", "-p", prompt, "--model", m, "--max-budget-usd", f"{budget:.2f}",
           "--max-turns", str(cfg("limits.max_turns", 60)), "--output-format", "json",
           "--permission-mode", "dontAsk", "--settings", settings, "--allowedTools", *tools]
    if constitution:
        cmd += ["--append-system-prompt-file", os.path.join(FACTORY_DIR, "constitution.md")]
    if schema:
        cmd += ["--json-schema", json.dumps(schema)]
    if ENV("FACTORY_DRY_RUN") == "1":            # $0 end-to-end test of the line with a deterministic stand-in
        cmd = ["python3", os.path.join(FACTORY_DIR, "dryrun_agent.py"), *cmd[1:]]
    env = {**os.environ, "FACTORY_ALLOWED_WRITES": "\n".join(allowed_writes),
           "FACTORY_PROTECTED": "\n".join(cfg("protected_paths", [])), "FACTORY_AGENT_STAGE": stage,
           "ADLC_ID": ID}
    for secret in ("FACTORY_BOT_TOKEN", "HOLDOUT_TOKEN"):     # the agent never holds a tracker token
        env.pop(secret, None)
    try:
        run = subprocess.run(cmd, capture_output=True, text=True, timeout=1800, env=env)
    finally:
        os.unlink(settings)
    try:
        out = json.loads(run.stdout)
    except json.JSONDecodeError:
        block(f"agent gave no JSON result (exit {run.returncode})", stage, f"```\n{run.stderr.strip()[-600:]}\n```")
    cost = float(out.get("total_cost_usd") or 0)
    SPENT_THIS_JOB[0] += cost
    denials = out.get("permission_denials") or []
    print(f"agent[{label or stage}]: model={m} subtype={out.get('subtype')} turns={out.get('num_turns')} "
          f"denied={len(denials)} cost=${cost:.4f}")
    for d in denials[:5]:
        print(f"  denied: {d.get('tool_name')} {json.dumps(d.get('tool_input', {}))[:160]}")
    if run.returncode != 0 or out.get("is_error"):
        said = str(out.get("result") or "")[:300]
        block(f"agent stopped: {out.get('subtype')}" + (f": {said}" if said else ""), stage,
              f"Budget for this call ${budget:.2f}, max turns {cfg('limits.max_turns', 60)}.")
    text = out.get("result") or ""
    if reason := human_flag(text):
        block(f"the agent flagged this for a human: {reason[:400]}", stage)
    out["_cost"] = cost
    return out


NOT_A_REASON = {"", "none", "n/a", "na", "-", "no", "nothing", "not needed", "none needed"}


def human_flag(text):
    """A flag counts only as the answer's last line, with a real reason."""
    lines = [l.strip().strip("`*_ ") for l in (text or "").splitlines() if l.strip()]
    if not lines or not lines[-1].startswith("FLAG_FOR_HUMAN:"):
        return None
    reason = lines[-1].split(":", 1)[1].strip().rstrip(".")
    first = re.split(r"[\s.,;:!]+", reason.lower(), maxsplit=1)[0] if reason else ""
    return None if reason.lower() in NOT_A_REASON or first in {"none", "n/a", "na", "nothing", "no"} else reason


def costs_line(stage_model, cost):
    return f"- Model: `{stage_model}`\n- Cost: ${cost:.4f} (ticket total so far ${ledger_cost() + SPENT_THIS_JOB[0]:.2f} " \
           f"of ${float(cfg('budgets.per_ticket_usd', 10)):.2f})\n- Pipeline: {PIPE_URL}"


# ---------- the hidden holdout repo ----------

def holdout_token():
    return ENV("HOLDOUT_TOKEN", "")


def holdout_files(iid=None):
    """{path: content} for holdout/<id>/ in the hidden repo. Only jobs in the 'holdout' environment can call this."""
    iid, tok, proj = iid or ID, holdout_token(), ENV("HOLDOUT_PROJECT_ID", "")
    if not tok or not proj:
        raise GitLabError("no holdout token in this job (only specs and verify get one)")
    tree = get_or_none("/repository/tree", {"path": f"holdout/{iid}", "recursive": "true", "per_page": 100},
                       project=proj, token=tok) or []
    out = {}
    for t in tree:
        if t["type"] == "blob":
            f = api("GET", f"/repository/files/{q(t['path'])}", query={"ref": "main"}, project=proj, token=tok)
            out[t["path"]] = base64.b64decode(f["content"]).decode()
    return out


def holdout_put(files, message):
    tok, proj = holdout_token(), ENV("HOLDOUT_PROJECT_ID", "")
    existing = holdout_files()
    actions = [{"action": "update" if p in existing else "create", "file_path": p, "content": c}
               for p, c in files.items()]
    api("POST", "/repository/commits", {"branch": "main", "commit_message": message, "actions": actions},
        project=proj, token=tok)


def read(path, default=None):
    if not os.path.exists(path):
        return default
    return open(path, encoding="utf-8").read()


def write_json(path, obj):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, sort_keys=True)
        f.write("\n")
