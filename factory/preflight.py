"""Preflight. Runs before pickup and touches no ticket, so a broken line fails here and the ticket stays ready.
Checks: the tracker token is valid and not about to expire, the model key is valid, every configured model is
served, MLflow answers. Uses free endpoints only. Never prints a secret."""
import json, os, sys, urllib.error, urllib.request
from datetime import date
import lib

WARN_DAYS = 14


def check():
    problems, warnings = [], []
    try:
        me = lib.http("GET", f"{lib.API}/personal_access_tokens/self", headers={"PRIVATE-TOKEN": lib.TOKEN})
        if me.get("expires_at"):
            left = (date.fromisoformat(me["expires_at"]) - date.today()).days
            if left < WARN_DAYS:
                warnings.append(f"tracker token '{me.get('name')}' expires in {left} day(s); rotate it soon")
        print(f"tracker token ok: {me.get('name')} (expires {me.get('expires_at')}, scopes {','.join(me.get('scopes', []))})")
    except lib.GitLabError as e:
        problems.append(f"tracker token rejected ({e}); rotate FACTORY_BOT_TOKEN")

    key = os.environ.get("ANTHROPIC_API_KEY", "")
    if os.environ.get("FACTORY_DRY_RUN") == "1":
        print("dry run: the model is a deterministic stand-in, the key is not checked")
    elif not key:
        problems.append("ANTHROPIC_API_KEY is not set")
    else:
        req = urllib.request.Request("https://api.anthropic.com/v1/models?limit=100",
                                     headers={"x-api-key": key, "anthropic-version": "2023-06-01"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                served = {m["id"] for m in json.load(r).get("data", [])}
            wanted = {lib.model(s) for s in ("specs", "plan", "build", "review", "judge")}
            if missing := sorted(m for m in wanted if m not in served):
                problems.append("models not served for this key: " + ", ".join(missing))
            print(f"model key ok; configured models served: {', '.join(sorted(wanted))}")
        except urllib.error.HTTPError as e:
            problems.append(f"model key rejected by the provider (HTTP {e.code}); rotate ANTHROPIC_API_KEY")
        except urllib.error.URLError as e:
            problems.append(f"model provider unreachable ({e.reason})")

    if len({lib.model("plan"), lib.model("review")}) < 2 or len({lib.model(s) for s in ("specs", "build", "judge")}) < 3:
        problems.append("one mind per job: plan/review and specs/build/judge must be different models")

    ml = os.environ.get("MLFLOW_INTERNAL_URI", "").rstrip("/")
    if ml:
        try:
            urllib.request.urlopen(f"{ml}/health", timeout=10).read()
            print("mlflow ok")
        except (urllib.error.URLError, OSError) as e:
            warnings.append(f"MLflow unreachable ({type(e).__name__}); ledger lines still go to git")
    return problems, warnings


def main():
    problems, warnings = check()
    for w in warnings:
        print(f"WARNING: {w}")
    if problems:
        for p in problems:
            print(f"PREFLIGHT FAILED: {p}")
        print("No ticket was touched. Fix the line, then run the pipeline again.")
        return 1
    print("preflight: the line is ready")
    return 0


if __name__ == "__main__":
    sys.exit(main())
