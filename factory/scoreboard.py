"""Factory scoreboard: DORA-style and factory metrics from every ticket's ledger.jsonl plus the GitLab API.
Usage: scoreboard.py --out <dir>   writes <dir>/scoreboard.json and a self-contained <dir>/scoreboard.html.
Env: GITLAB_INTERNAL_URL or GITLAB_URL, CI_PROJECT_ID (default 3), FACTORY_BOT_TOKEN or GITLAB_TOKEN,
optional MLFLOW_INTERNAL_URI. Stdlib only. Never prints tokens."""
import argparse, base64, html, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone

STAGES = ["pickup", "specs", "plan", "analyze", "review", "build", "test", "verify", "judge", "evidence", "change_request"]
FAILED = ("fail", "blocked")


def parse_ts(s):
    if not s:
        return None
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def ticket_state(issue, mr):
    if mr and mr.get("state") == "merged":
        return "merged"
    for label in issue.get("labels") or []:
        if label.startswith("state::"):
            return label.split("::", 1)[1]
    return "closed" if issue.get("state") == "closed" else "draft"


def ticket_id_of(branch):
    m = re.match(r"adlc/(\d+)-", branch or "")
    return int(m.group(1)) if m else None


def pct(a, b):
    return round(100.0 * a / b, 1) if b else None


def compute(issues, mrs, ledgers, scorecards, now=None):
    """Pure metric computation. issues/mrs are GitLab API dicts; ledgers {iid: [lines]}; scorecards {iid: dict}."""
    now = now or datetime.now(timezone.utc)
    mr_by_ticket = {}
    for mr in mrs:
        tid = ticket_id_of(mr.get("source_branch"))
        if tid is None:
            continue
        prev = mr_by_ticket.get(tid)
        if prev is None or (mr.get("state") == "merged" and prev.get("state") != "merged"):
            mr_by_ticket[tid] = mr

    tickets, stage_stats = [], {}
    for issue in sorted(issues, key=lambda i: i["iid"]):
        iid = issue["iid"]
        lines = ledgers.get(iid) or ledgers.get(str(iid)) or []
        mr = mr_by_ticket.get(iid)
        state = ticket_state(issue, mr)
        created, merged = parse_ts(issue.get("created_at")), parse_ts(mr.get("merged_at")) if mr else None
        lead_h = round((merged - created).total_seconds() / 3600, 2) if created and merged else None
        cost = round(sum(float(l.get("cost_usd") or 0) for l in lines), 4)
        seconds = round(sum(float(l.get("seconds") or 0) for l in lines), 1)
        pipelines = {l.get("pipeline") for l in lines if l.get("pipeline")}
        rounds = sum(max(0, int(l.get("round") or 1) - 1) for l in lines)
        rework = max(0, len(pipelines) - 1) + rounds
        hit_failure = any(l.get("result") in FAILED for l in lines) or state in ("blocked", "rejected")
        cost_by_stage = {}
        for l in lines:
            st = l.get("stage", "?")
            cost_by_stage[st] = round(cost_by_stage.get(st, 0) + float(l.get("cost_usd") or 0), 4)
            s = stage_stats.setdefault(st, {"pass": 0, "fail": 0, "blocked": 0, "skipped": 0, "cost_usd": 0.0,
                                            "seconds": 0.0, "tickets": set()})
            s[l.get("result", "fail") if l.get("result") in s else "fail"] += 1
            s["cost_usd"] += float(l.get("cost_usd") or 0)
            s["seconds"] += float(l.get("seconds") or 0)
            if l.get("result") in ("pass", "skipped"):
                s["tickets"].add(iid)
        sc = scorecards.get(iid) or scorecards.get(str(iid)) or {}
        vis, hold = sc.get("visible") or {}, sc.get("holdout") or {}
        vis_pct, hold_pct = pct(vis.get("passed", 0), vis.get("total", 0)), pct(hold.get("passed", 0), hold.get("total", 0))
        last_metrics = {}
        for l in lines:
            for k in ("holdout_pass_rate", "mutation_score", "coverage", "satisfaction"):
                if l.get(k) is not None:
                    last_metrics[k] = l[k]
        if hold_pct is None and last_metrics.get("holdout_pass_rate") is not None:
            hold_pct = round(100.0 * float(last_metrics["holdout_pass_rate"]), 1)
        judge = sc.get("judge") or {}
        tickets.append({
            "id": iid, "title": issue.get("title", ""), "state": state,
            "created_at": issue.get("created_at"), "merged_at": mr.get("merged_at") if mr else None,
            "mr": mr.get("web_url") if mr else None, "lead_time_h": lead_h,
            "picked_up": bool(lines) or state not in ("draft", "ready"),
            "first_pass": state == "merged" and not hit_failure, "hit_failure": hit_failure,
            "cost_usd": cost, "agent_seconds": seconds, "pipelines": len(pipelines), "rework": rework,
            "cost_by_stage": cost_by_stage,
            "visible_pass_pct": vis_pct, "holdout_pass_pct": hold_pct,
            "holdout_gap_pct": round(vis_pct - hold_pct, 1) if vis_pct is not None and hold_pct is not None else None,
            "coverage": sc.get("coverage", last_metrics.get("coverage")),
            "mutation_score": sc.get("mutation_score", last_metrics.get("mutation_score")),
            "anticheat_findings": sc.get("anticheat_findings"), "bandit_high": sc.get("bandit_high"),
            "judge_verdict": judge.get("verdict"),
            "satisfaction": judge.get("satisfaction", last_metrics.get("satisfaction")),
        })

    picked = [t for t in tickets if t["picked_up"]]
    merged = [t for t in tickets if t["state"] == "merged"]
    leads = [t["lead_time_h"] for t in merged if t["lead_time_h"] is not None]
    first_created = min((parse_ts(t["created_at"]) for t in tickets if t["created_at"]), default=None)
    weeks = max(1.0, (now - first_created).total_seconds() / (7 * 86400)) if first_created else 1.0
    total_cost = round(sum(t["cost_usd"] for t in tickets), 4)

    def avg(key, rows):
        vals = [float(r[key]) for r in rows if r.get(key) is not None]
        return round(sum(vals) / len(vals), 3) if vals else None

    stages = []
    for st in STAGES + sorted(set(stage_stats) - set(STAGES)):
        s = stage_stats.get(st)
        if not s:
            continue
        ran = s["pass"] + s["fail"] + s["blocked"]
        stages.append({"stage": st, "pass": s["pass"], "fail": s["fail"], "blocked": s["blocked"],
                       "skipped": s["skipped"], "pass_rate_pct": pct(s["pass"], ran),
                       "cost_usd": round(s["cost_usd"], 4), "seconds": round(s["seconds"], 1),
                       "tickets_reached": len(s["tickets"])})
    overall = {
        "tickets": len(tickets), "picked_up": len(picked), "merged": len(merged),
        "lead_time_h_median": sorted(leads)[len(leads) // 2] if leads else None,
        "lead_time_h_mean": round(sum(leads) / len(leads), 2) if leads else None,
        "throughput_per_week": round(len(merged) / weeks, 2),
        "first_pass_yield_pct": pct(sum(t["first_pass"] for t in merged), len(merged)),
        "change_fail_rate_pct": pct(sum(t["hit_failure"] for t in picked), len(picked)),
        "rework_rounds": sum(t["rework"] for t in tickets),
        "cost_usd_total": total_cost,
        "cost_per_ticket_usd": round(total_cost / len(picked), 4) if picked else None,
        "cost_per_merged_ticket_usd": round(sum(t["cost_usd"] for t in merged) / len(merged), 4) if merged else None,
        "holdout_gap_pct_mean": avg("holdout_gap_pct", tickets),
        "mutation_score_mean": avg("mutation_score", tickets),
        "satisfaction_mean": avg("satisfaction", tickets),
    }
    return {"generated_at": now.isoformat(timespec="seconds"), "overall": overall, "stages": stages,
            "tickets": tickets}


# ---------- I/O ----------

class GitLab:
    def __init__(self, base, project, token):
        self.api, self.project, self.token = base.rstrip("/") + "/api/v4", project, token

    def get(self, path, query=None):
        url = f"{self.api}/projects/{self.project}{path}"
        if query:
            url += "?" + urllib.parse.urlencode(query)
        req = urllib.request.Request(url, headers={"PRIVATE-TOKEN": self.token})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r)

    def all(self, path, query=None):
        out, page = [], 1
        while True:
            batch = self.get(path, {**(query or {}), "per_page": 100, "page": page})
            out += batch
            if len(batch) < 100:
                return out
            page += 1

    def file(self, path, ref):
        try:
            data = self.get(f"/repository/files/{urllib.parse.quote(path, safe='')}", {"ref": ref})
            return base64.b64decode(data["content"]).decode("utf-8")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise


def gather(gl):
    issues = [i for i in gl.all("/issues", {"state": "all"}) if "factory::dry-run" not in (i.get("labels") or [])]
    mrs = gl.all("/merge_requests", {"state": "all"})
    branches = {}
    for mr in mrs:
        tid = ticket_id_of(mr.get("source_branch"))
        if tid is not None:
            branches.setdefault(tid, []).append(mr["source_branch"])
    ledgers, scorecards = {}, {}
    for issue in issues:
        iid = issue["iid"]
        refs = branches.get(iid, []) + ["main"]
        try:
            refs += [b["name"] for b in gl.get("/repository/branches", {"search": f"adlc/{iid}-"})
                     if b["name"].startswith(f"adlc/{iid}-")]
        except urllib.error.HTTPError:
            pass
        for ref in dict.fromkeys(refs):
            raw = gl.file(f"adlc/{iid}/ledger.jsonl", ref)
            if raw is None:
                continue
            ledgers[iid] = [json.loads(l) for l in raw.splitlines() if l.strip()]
            sc = gl.file(f"adlc/{iid}/scorecard.json", ref)
            if sc:
                try:
                    scorecards[iid] = json.loads(sc)
                except json.JSONDecodeError:
                    pass
            break
    return issues, mrs, ledgers, scorecards


def http(method, url, data=None):
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, body, {"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(req, timeout=20) as r:
        raw = r.read()
        return json.loads(raw) if raw else {}


def mlflow_log(base_uri, overall):
    base = base_uri.rstrip("/") + "/api/2.0/mlflow"
    name = "adlc-scoreboard"
    try:
        exp = http("GET", f"{base}/experiments/get-by-name?experiment_name={name}")["experiment"]["experiment_id"]
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        exp = http("POST", f"{base}/experiments/create", {"name": name})["experiment_id"]
    ms = int(time.time() * 1000)
    run_id = http("POST", f"{base}/runs/create", {"experiment_id": exp, "start_time": ms,
                                                  "run_name": "scoreboard"})["run"]["info"]["run_id"]
    metrics = [{"key": k, "value": float(v), "timestamp": ms, "step": 0}
               for k, v in overall.items() if isinstance(v, (int, float)) and v is not None]
    http("POST", f"{base}/runs/log-batch", {"run_id": run_id, "metrics": metrics})
    http("POST", f"{base}/runs/update", {"run_id": run_id, "status": "FINISHED", "end_time": ms})


# ---------- HTML ----------

def fmt(v, suffix="", none="—", digits=1):
    if v is None:
        return none
    if isinstance(v, float):
        v = f"{v:.{digits}f}"
    return f"{v}{suffix}"


def hours(h):
    if h is None:
        return "—"
    if h < 1:
        return f"{h * 60:.0f} min"
    if h < 48:
        return f"{h:.1f} h"
    return f"{h / 24:.1f} d"


def bars_svg(items, unit_fmt, width=520, bar_h=22, gap=10, label_w=130):
    """items: [(label, value)] -> horizontal bar chart as inline SVG."""
    items = [(l, v) for l, v in items if v is not None]
    if not items:
        return '<p class="muted">No data yet.</p>'
    vmax = max(v for _, v in items) or 1
    plot_w = width - label_w - 90
    h = len(items) * (bar_h + gap)
    out = [f'<svg viewBox="0 0 {width} {h}" width="100%" role="img" class="chart">']
    for i, (label, v) in enumerate(items):
        y = i * (bar_h + gap)
        w = max(2, plot_w * v / vmax)
        out.append(f'<text x="{label_w - 10}" y="{y + bar_h * 0.7}" text-anchor="end" class="axis">'
                   f'{html.escape(str(label))}</text>')
        out.append(f'<rect x="{label_w}" y="{y}" width="{w:.1f}" height="{bar_h}" rx="5" class="bar"/>')
        out.append(f'<text x="{label_w + w + 8:.1f}" y="{y + bar_h * 0.7}" class="val">{html.escape(unit_fmt(v))}</text>')
    out.append("</svg>")
    return "".join(out)


def render_html(data):
    o, esc = data["overall"], html.escape
    tiles = [
        ("Tickets merged", f'{o["merged"]}<span class="of">/{o["tickets"]}</span>', "idea → human merge"),
        ("Lead time (median)", hours(o["lead_time_h_median"]), "ticket created → MR merged"),
        ("First-pass yield", fmt(o["first_pass_yield_pct"], "%"), "merged with no stop of the line"),
        ("Change-fail rate", fmt(o["change_fail_rate_pct"], "%"), "picked-up tickets that hit an andon"),
        ("Cost / merged ticket", f'${o["cost_per_merged_ticket_usd"]:.2f}'
         if o["cost_per_merged_ticket_usd"] is not None else "—", f'total ${o["cost_usd_total"]:.2f}'),
        ("Holdout gap", fmt(o["holdout_gap_pct_mean"], " pts"), "visible − hidden test pass rate"),
        ("Mutation score", fmt(o["mutation_score_mean"] * 100 if o["mutation_score_mean"] is not None
                               and o["mutation_score_mean"] <= 1 else o["mutation_score_mean"], "%"),
         "injected bugs the tests caught"),
        ("Satisfaction", fmt(o["satisfaction_mean"], digits=2), "judge score per requirement, 0–1"),
    ]
    tile_html = "".join(f'<div class="tile"><div class="k">{esc(k)}</div><div class="v">{v}</div>'
                        f'<div class="s">{esc(s)}</div></div>' for k, v, s in tiles)

    stages = data["stages"]
    reached_max = max([s["tickets_reached"] for s in stages] + [1])
    funnel = "".join(
        f'<div class="fstep"><div class="fname">{esc(s["stage"])}</div>'
        f'<div class="ftrack"><div class="ffill" style="width:{100 * s["tickets_reached"] / reached_max:.0f}%"></div></div>'
        f'<div class="fnum">{s["tickets_reached"]}</div>'
        f'<div class="fmeta">{fmt(s["pass_rate_pct"], "% pass")} · {s["fail"] + s["blocked"]} stops</div></div>'
        for s in stages) or '<p class="muted">No stage has run yet.</p>'

    cost_chart = bars_svg([(s["stage"], s["cost_usd"]) for s in stages if s["cost_usd"] > 0], lambda v: f"${v:.3f}")
    lead_chart = bars_svg([(f'#{t["id"]}', t["lead_time_h"]) for t in data["tickets"]], hours)

    rows = []
    for t in data["tickets"]:
        title = esc(t["title"][:70])
        if t["mr"]:
            title = f'<a href="{esc(t["mr"])}">{title}</a>'
        rows.append(
            f'<tr><td class="num">#{t["id"]}</td><td>{title}</td>'
            f'<td><span class="chip {esc(t["state"])}">{esc(t["state"])}</span></td>'
            f'<td class="num">{hours(t["lead_time_h"])}</td><td class="num">${t["cost_usd"]:.3f}</td>'
            f'<td class="num">{t["pipelines"]}</td><td class="num">{t["rework"]}</td>'
            f'<td class="num">{fmt(t["visible_pass_pct"], "%")}</td><td class="num">{fmt(t["holdout_pass_pct"], "%")}</td>'
            f'<td class="num">{fmt(t["mutation_score"])}</td><td class="num">{fmt(t["satisfaction"], digits=2)}</td></tr>')
    table = "".join(rows) or '<tr><td colspan="11" class="muted">No tickets yet.</td></tr>'
    gen = esc(data["generated_at"])

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Factory Scoreboard</title>
<style>
:root {{ --bg:#f6f7f9; --card:#ffffff; --ink:#14161a; --muted:#646b76; --line:#e3e6eb; --accent:#4f46e5;
  --accent2:#06b6d4; --ok:#15803d; --okbg:#dcfce7; --warn:#b45309; --warnbg:#fef3c7; --bad:#b91c1c; --badbg:#fee2e2;
  --info:#1d4ed8; --infobg:#dbeafe; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg:#0c0e12; --card:#151820; --ink:#eef0f4; --muted:#9aa3b2;
  --line:#262b36; --accent:#818cf8; --accent2:#22d3ee; --ok:#4ade80; --okbg:#0f2e1c; --warn:#fbbf24; --warnbg:#33260a;
  --bad:#f87171; --badbg:#3a1414; --info:#93c5fd; --infobg:#132a4d; }} }}
* {{ box-sizing:border-box; }}
body {{ margin:0; background:var(--bg); color:var(--ink); font:15px/1.5 ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif; }}
.wrap {{ max-width:1180px; margin:0 auto; padding:32px 16px 48px; }}
header {{ display:flex; flex-wrap:wrap; align-items:flex-end; justify-content:space-between; gap:12px; margin-bottom:24px; }}
h1 {{ margin:0; font-size:28px; letter-spacing:-.02em; }}
h1 .grad {{ background:linear-gradient(90deg,var(--accent),var(--accent2)); -webkit-background-clip:text; background-clip:text; color:transparent; }}
.sub {{ color:var(--muted); margin-top:4px; }}
.stamp {{ color:var(--muted); font-size:13px; }}
.tiles {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:12px; margin-bottom:20px; }}
.tile {{ background:var(--card); border:1px solid var(--line); border-radius:14px; padding:16px 18px; }}
.tile .k {{ color:var(--muted); font-size:12px; text-transform:uppercase; letter-spacing:.06em; }}
.tile .v {{ font-size:30px; font-weight:700; letter-spacing:-.02em; margin:4px 0 2px; font-variant-numeric:tabular-nums; }}
.tile .v .of {{ font-size:18px; color:var(--muted); font-weight:500; }}
.tile .s {{ color:var(--muted); font-size:12.5px; }}
.grid2 {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(340px,1fr)); gap:12px; margin-bottom:20px; }}
.card {{ background:var(--card); border:1px solid var(--line); border-radius:14px; padding:18px; overflow:hidden; }}
.card h2 {{ margin:0 0 12px; font-size:15px; }}
.chart .axis {{ fill:var(--muted); font-size:12px; }} .chart .val {{ fill:var(--ink); font-size:12px; font-variant-numeric:tabular-nums; }}
.chart .bar {{ fill:var(--accent); }}
.fstep {{ display:grid; grid-template-columns:110px 1fr 34px; gap:4px 10px; align-items:center; margin-bottom:10px; }}
.fname {{ font-size:13px; }} .fnum {{ text-align:right; font-weight:600; font-variant-numeric:tabular-nums; }}
.ftrack {{ height:12px; background:var(--line); border-radius:99px; overflow:hidden; }}
.ffill {{ height:100%; background:linear-gradient(90deg,var(--accent),var(--accent2)); border-radius:99px; }}
.fmeta {{ grid-column:2 / 4; color:var(--muted); font-size:12px; margin-top:-4px; }}
.tablewrap {{ overflow-x:auto; }}
table {{ width:100%; border-collapse:collapse; font-size:13.5px; }}
th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid var(--line); white-space:nowrap; }}
th {{ color:var(--muted); font-weight:600; font-size:12px; text-transform:uppercase; letter-spacing:.05em; }}
td.num, th.num {{ text-align:right; font-variant-numeric:tabular-nums; }}
a {{ color:var(--accent); text-decoration:none; }} a:hover {{ text-decoration:underline; }}
.chip {{ display:inline-block; padding:2px 9px; border-radius:99px; font-size:12px; font-weight:600; background:var(--infobg); color:var(--info); }}
.chip.merged, .chip.done {{ background:var(--okbg); color:var(--ok); }}
.chip.blocked, .chip.rejected {{ background:var(--badbg); color:var(--bad); }}
.chip.in-review, .chip.in-progress {{ background:var(--warnbg); color:var(--warn); }}
.muted {{ color:var(--muted); }}
footer {{ margin-top:22px; color:var(--muted); font-size:13px; text-align:center; }}
</style></head>
<body><div class="wrap">
<header><div><h1><span class="grad">AI Software Factory</span> · Scoreboard</h1>
<div class="sub">Signed intent in, merged change out. Two human decisions, everything else measured.</div></div>
<div class="stamp">Generated {gen}</div></header>
<section class="tiles">{tile_html}</section>
<section class="grid2">
<div class="card"><h2>Stage funnel: tickets that cleared each stage</h2>{funnel}</div>
<div class="card"><h2>Agent cost per stage</h2>{cost_chart}<h2 style="margin-top:18px">Idea-to-merge lead time per ticket</h2>{lead_chart}</div>
</section>
<section class="card"><h2>Tickets</h2><div class="tablewrap"><table>
<thead><tr><th class="num">Id</th><th>Title</th><th>State</th><th class="num">Lead time</th><th class="num">Cost</th>
<th class="num">Runs</th><th class="num">Rework</th><th class="num">Visible</th><th class="num">Holdout</th>
<th class="num">Mutation</th><th class="num">Satisf.</th></tr></thead>
<tbody>{table}</tbody></table></div></section>
<footer>Every number comes from ledger.jsonl + the GitLab API.</footer>
</div></body></html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    base = os.environ.get("GITLAB_INTERNAL_URL") or os.environ.get("GITLAB_URL")
    token = os.environ.get("FACTORY_BOT_TOKEN") or os.environ.get("GITLAB_TOKEN")
    if not base or not token:
        print("scoreboard: set GITLAB_INTERNAL_URL/GITLAB_URL and FACTORY_BOT_TOKEN/GITLAB_TOKEN")
        return 2
    gl = GitLab(base, os.environ.get("CI_PROJECT_ID", "3"), token)
    data = compute(*gather(gl))
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "scoreboard.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    with open(os.path.join(args.out, "scoreboard.html"), "w", encoding="utf-8") as f:
        f.write(render_html(data))
    o = data["overall"]
    print(f"scoreboard: {o['tickets']} tickets, {o['merged']} merged, median lead time {hours(o['lead_time_h_median'])}, "
          f"total cost ${o['cost_usd_total']:.2f} -> {args.out}/scoreboard.html")
    mlflow = os.environ.get("MLFLOW_INTERNAL_URI", "")
    if mlflow:
        try:
            mlflow_log(mlflow, o)
            print("mlflow: scoreboard run logged to experiment adlc-scoreboard")
        except Exception as e:
            print(f"mlflow: could not log ({type(e).__name__})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
