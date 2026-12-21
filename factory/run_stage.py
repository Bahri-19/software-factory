"""Runs one factory stage and records ONE ledger line per run: ticket, stage, model, time, cost, result.
- The line is appended to adlc/<id>/ledger.jsonl on the ticket branch via the GitLab API, so the stage's own
  git checkout is never touched.
- The same run is logged to MLflow (experiment 'adlc-factory') with cost, duration and pass/fail.
- The stage's exit code is passed through, so a failed gate still stops the line.
- Logging problems are reported but never fail a stage. Never prints secrets.
Usage: run_stage.py <stage> <command...>"""
import base64, json, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone

STAGE, CMD = sys.argv[1], sys.argv[2:]
API = os.environ["GITLAB_INTERNAL_URL"].rstrip("/") + "/api/v4"
PROJECT = os.environ["CI_PROJECT_ID"]
TOKEN = os.environ["FACTORY_BOT_TOKEN"]
MLFLOW = os.environ.get("MLFLOW_INTERNAL_URI", "").rstrip("/")
EXPERIMENT = "adlc-factory"
BASE_KEYS = {"ticket", "stage", "model", "cost_usd", "agent_calls", "num_turns", "seconds", "result",
             "pipeline", "job", "at"}

def http(method, url, data=None, headers=None):
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, body, {"Content-Type": "application/json", **(headers or {})}, method=method)
    with urllib.request.urlopen(req, timeout=20) as r:
        raw = r.read()
        return json.loads(raw) if raw else {}

def ticket():
    iid, branch = os.environ.get("ADLC_ID", ""), os.environ.get("ADLC_BRANCH", "")
    if not iid and os.path.exists("factory.env"):          # pickup writes its handoff here
        env = dict(l.strip().split("=", 1) for l in open("factory.env") if "=" in l)
        iid, branch = env.get("ADLC_ID", ""), env.get("ADLC_BRANCH", "")
    return iid, branch

def append_ledger(iid, branch, line):
    path, hdr = f"adlc/{iid}/ledger.jsonl", {"PRIVATE-TOKEN": TOKEN}
    url = f"{API}/projects/{PROJECT}/repository/files/{urllib.parse.quote(path, safe='')}?ref={urllib.parse.quote(branch, safe='')}"
    try:
        content, action = base64.b64decode(http("GET", url, headers=hdr)["content"]).decode(), "update"
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        content, action = "", "create"
    content += json.dumps(line, sort_keys=True) + "\n"
    http("POST", f"{API}/projects/{PROJECT}/repository/commits", {
        "branch": branch,
        "commit_message": f"ledger: {line['stage']} {line['result']} (pipeline {line['pipeline']})",
        "actions": [{"action": action, "file_path": path, "content": content}]}, headers=hdr)

def mlflow_log(line, start_ms, ok):
    base = f"{MLFLOW}/api/2.0/mlflow"
    try:
        exp = http("GET", f"{base}/experiments/get-by-name?experiment_name={EXPERIMENT}")["experiment"]["experiment_id"]
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        exp = http("POST", f"{base}/experiments/create", {"name": EXPERIMENT})["experiment_id"]
    end_ms = start_ms + int(line["seconds"] * 1000)
    run_id = http("POST", f"{base}/runs/create", {
        "experiment_id": exp, "start_time": start_ms, "run_name": f"#{line['ticket']} {line['stage']}",
        "tags": [{"key": k, "value": str(line[k])} for k in ("ticket", "stage", "result", "pipeline", "job")]})["run"]["info"]["run_id"]
    http("POST", f"{base}/runs/log-batch", {
        "run_id": run_id,
        "metrics": [{"key": "cost_usd", "value": line["cost_usd"], "timestamp": end_ms, "step": 0},
                    {"key": "duration_s", "value": line["seconds"], "timestamp": end_ms, "step": 0},
                    {"key": "passed", "value": 1.0 if ok else 0.0, "timestamp": end_ms, "step": 0},
                    {"key": "num_turns", "value": line["num_turns"], "timestamp": end_ms, "step": 0},
                    *[{"key": k, "value": line[k], "timestamp": end_ms, "step": 0} for k in line
                      if k not in BASE_KEYS and isinstance(line[k], float)]],
        "params": [{"key": "stage", "value": line["stage"]}, {"key": "model", "value": line["model"] or "none"},
                   {"key": "ticket", "value": str(line["ticket"])}]})
    http("POST", f"{base}/runs/update", {"run_id": run_id, "status": "FINISHED" if ok else "FAILED", "end_time": end_ms})

def main():
    started = time.time()
    proc = subprocess.Popen(CMD, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    out = []
    for l in proc.stdout:
        sys.stdout.write(l); sys.stdout.flush(); out.append(l)
    rc = proc.wait()
    text, seconds = "".join(out), round(time.time() - started, 2)
    iid, branch = ticket()
    if not iid:
        print("ledger: no ticket in this run, nothing to record")
        return rc
    costs = [float(c) for c in re.findall(r"cost=\$([0-9.]+)", text)]
    models = sorted(set(re.findall(r"agent\[[^\]]*\]: model=(\S+)", text)))
    turns = sum(int(t) for t in re.findall(r"agent\[[^\]]*\]: .*?turns=(\d+)", text))
    metrics = {k: float(v) for k, v in re.findall(r"^metric:(\w+)=([-0-9.eE]+)\s*$", text, re.M)}
    if rc == 0:
        result = "skipped" if re.search(r"\(skipped\)|\bskipped\b", text) and not costs else "pass"
    else:
        result = "blocked" if "BLOCKED" in text else "fail"
    line = {"ticket": int(iid), "stage": STAGE, "model": ",".join(models),
            "cost_usd": round(sum(costs), 4), "agent_calls": len(costs), "num_turns": turns,
            "seconds": seconds, "result": result,
            "pipeline": int(os.environ.get("CI_PIPELINE_ID", "0")), "job": int(os.environ.get("CI_JOB_ID", "0")),
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **metrics}
    try:
        append_ledger(iid, branch, line)
        print(f"ledger: {STAGE} {result} recorded in adlc/{iid}/ledger.jsonl")
    except Exception as e:
        print(f"ledger: could not record ({type(e).__name__})")
    if MLFLOW:
        try:
            mlflow_log(line, int(started * 1000), rc == 0)
            print(f"mlflow: run '#{iid} {STAGE}' logged to experiment {EXPERIMENT}")
        except Exception as e:
            print(f"mlflow: could not log ({type(e).__name__})")
    return rc

if __name__ == "__main__":
    sys.exit(main())
