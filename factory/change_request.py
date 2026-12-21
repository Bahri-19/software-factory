"""Change request. Opens the merge request from the ticket branch with the evidence an approver needs to decide
from the MR alone: the scorecard (visible vs holdout, anti-cheat, security, coverage, mutation), the judge's
per-requirement verdict, screenshots, cost and every artefact. The factory token can open it; branch protection
stops it from merging. Human decision 2 is with the approver."""
import json, os, sys
import lib, checks
from lib import api, comment

STAGE = "change_request"


def main():
    lib.need_ticket(STAGE)
    lib.clone_ticket()
    iid, branch = lib.ID, lib.BRANCH
    web = lib.ENV("CI_PROJECT_URL", "http://gitlab.localhost:8929/root/factory")
    issue = api("GET", f"/issues/{iid}")
    card = json.loads(lib.read(f"adlc/{iid}/scorecard.json", "{}"))
    judge = json.loads(lib.read(f"adlc/{iid}/judge.json", "{}"))
    review = json.loads(lib.read(f"adlc/{iid}/review.json", "{}"))
    rids = checks.req_ids(lib.read(f"adlc/{iid}/intent.md", ""))
    link = lambda p: f"[`{p}`]({web}/-/blob/{branch}/{p})"
    files = lambda d: sorted(os.path.join(r, f) for r, _, fs in os.walk(d) for f in fs)
    artefacts, tests = files(f"adlc/{iid}"), files(f"tests/acceptance/{iid}")
    vis, hold = card.get("visible", {}), card.get("holdout", {})
    per = {r["req_id"]: r for r in judge.get("requirements", [])}
    cost = lib.ledger_cost()
    ms = card.get("mutation_score")
    mut = f"{ms:.0%}" if isinstance(ms, (int, float)) else "n/a"

    desc = [f"Closes #{iid}: {issue['title']}", "",
            "## Scorecard", "| Gate | Result |", "|---|---|",
            f"| Visible acceptance tests (frozen at specs) | **{vis.get('passed')}/{vis.get('total')}** |",
            f"| Holdout tests (the builder never saw them) | **{hold.get('passed')}/{hold.get('total')}** |",
            f"| Holdout gap (visible % − holdout %) | {card.get('holdout_gap', 0):.0%} |",
            f"| Anti-cheat findings | {len(card.get('anticheat_findings') or [])} |",
            f"| Bandit high / medium | {card.get('bandit_high')} / {card.get('bandit_medium')} |",
            f"| Secrets | {card.get('secrets')} |",
            f"| Coverage | {card.get('coverage') and round(card['coverage'])}% |",
            f"| Mutation score | {mut} |",
            f"| Review ({review.get('model')}) | {review.get('verdict')} in round {review.get('round')} |",
            f"| Judge ({judge.get('model')}) | {judge.get('verdict')}, satisfaction **{judge.get('satisfaction', 0):.0%}** |",
            f"| Factory cost for this ticket | ${cost:.2f} |", ""]
    if card.get("warnings"):
        desc += ["Warnings:", *[f"- {w}" for w in card["warnings"]], ""]
    desc += ["## Requirements, judged", "| Req | Judge | Evidence |", "|---|---|---|",
             *[f"| {r} | {per.get(r, {}).get('verdict', '?')} | {per.get(r, {}).get('evidence', '')[:160]} |" for r in rids], ""]
    shots = card.get("evidence") or []
    if shots:
        desc += ["## Screenshots (headless browser, one per requirement)", ""]
        desc += [f"**{os.path.splitext(os.path.basename(s))[0]}**\n\n![{s}]({web}/-/raw/{branch}/{s})\n" for s in shots]
    desc += ["## Every artefact", *[f"- {link(p)}" for p in artefacts if "/evidence/" not in p], "",
             "## Acceptance tests (frozen)", *[f"- {link(p)}" for p in tests], "",
             f"## Pipeline\n{lib.PIPE_URL}", "",
             "## Decision (human decision 2)",
             "The approver merges, or rejects with the reason as the last comment. The factory token cannot merge."]

    title = f"Factory: {issue['title']} (ticket #{iid})"
    existing = api("GET", "/merge_requests", query={"source_branch": branch, "state": "opened"})
    if existing:
        mr = api("PUT", f"/merge_requests/{existing[0]['iid']}", {"description": "\n".join(desc)})
        print(f"change request already open: !{mr['iid']} (description refreshed)")
    else:
        mr = api("POST", "/merge_requests", {"source_branch": branch, "target_branch": "main", "title": title,
                                             "description": "\n".join(desc), "remove_source_branch": False,
                                             "labels": "factory"})
        print(f"opened change request !{mr['iid']}")
    lib.set_state("in-review")
    comment(f"**Change request ready for the approver**: {mr['web_url']}\n\n"
            f"Visible {vis.get('passed')}/{vis.get('total')}, holdout {hold.get('passed')}/{hold.get('total')}, "
            f"judge satisfaction {judge.get('satisfaction', 0):.0%}, cost ${cost:.2f}. Human decision 2 is with the approver.")
    print(f"ticket #{iid} moved to state::in-review")
    return 0


if __name__ == "__main__":
    sys.exit(main())
