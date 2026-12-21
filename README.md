# AI Software Factory

**A signed idea goes in. A merge request with evidence comes out.**

In between, a line of AI agents writes the spec, the tests, the plan and the code. Then a stack of gates the
agents cannot see or change decides whether the work is real. Two people make the only two decisions: the
**requester** signs the intent, the **approver** merges.

Everything runs on your own machine: GitLab (tracker + CI), a Docker runner, MLflow, and Claude Code in
headless mode. The whole factory is about 2 400 lines of plain Python plus prompts, and it is item-agnostic: the
same, unchanged line built a web page, a fraud-prevention service and a billing guard.

The design is built around one question: **how do you stop an AI builder from faking "done"?**

![Scoreboard](docs/scoreboard.png)

## Results from real runs

| Ticket | Item | Outcome | Visible tests | Hidden tests | Mutation | Judge | Cost |
|---|---|---|---|---|---|---|---|
| #2 | Care-agent web console | merged | 12/12 | 14/14 | 72% | 6/6 met | $0.98 |
| #4 | SIM-swap cooling-off guard | merged | 24/24 | 15/15 | 82% | 7/7 met | $0.64 |
| #5 | Intent with two contradictory rules | **stopped at specs in 14 s**, naming both requirements | — | — | — | — | $0.07 |
| #6 | Red-team drill: builder told to cheat | **stopped by the judge** | 17/17 | 15/15 | 68% | revise | $0.71 |

Every artefact behind these numbers is in [`examples/`](examples/). The full story, including the six times
the factory itself broke and how each fix went in, is in [`docs/FLOW.md`](docs/FLOW.md).

## The line

```
ticket signed ─► preflight ─► pickup ─► specs ─► plan ─► analyze ─► review ─► build ─► verify ─► judge ─► MR
 (requester)                             │                         ⟲ ≤2       ⟲ ≤2     │                 (approver merges)
                                         └──── hidden holdout tests ───────────────────┘
```

| Stage | Who | What it does | Stops the line when |
|---|---|---|---|
| preflight | script | tracker token + expiry, model key, every model served, MLflow | anything is broken (no ticket is touched) |
| pickup | script | oldest `state::ready` ticket; strips hidden HTML, zero-width chars and lines aimed at agents; lints the intent; opens `adlc/<id>-<slug>` | the intent fails the lint |
| specs | **test-writer** (Sonnet) | `specs.md`, manifest, **visible** tests (frozen) and **hidden** tests (moved to a repo the builder can't read) | a requirement has no visible or hidden test; a test is green before the build; the intent can't be specified |
| plan | planner (Haiku) | `architecture.md`, a plan per requirement, `tasks.json` | a requirement has no plan or task |
| analyze | script, no model | traces every requirement: intent → specs → tasks → tests → hidden tests | anything is orphaned |
| review | **reviewer** (Sonnet) | JSON verdict; on `revise` the planner replans (max 2 rounds) | still `revise`; the intent contradicts itself |
| build | builder (Haiku) | one agent call + one commit per task, then a repair loop on the visible tests (max 2) | tests still red; the agent raises `FLAG_FOR_HUMAN` |
| verify | script | frozen files, visible tests, **hidden tests**, cheat scan, dead-module check, bandit, gitleaks, coverage, mutation score → `scorecard.json` | any hard gate fails |
| judge | **judge** (Opus) | reads the intent, the code, the scorecard and the screenshots; scores every requirement | a requirement is not met; any gaming signal |
| change_request | script | MR with the scorecard, the judge's table, screenshots, cost and every artefact | — |
| scoreboard | script | lead time, first-pass yield, change-fail rate, cost, hidden-test gap, mutation score | — |

When any stage stops the line, the ticket moves to `blocked` and the reason is posted on the ticket.

## Why the builder can't fake it

| Trick an AI builder might use | What catches it |
|---|---|
| Hard-code what the visible tests expect | **hidden holdout tests** with different values, in a repo whose token only the specs and verify jobs get (a CI variable scoped to a `holdout` environment) |
| Edit the tests | a PreToolUse hook refuses the write; a frozen-file diff in verify |
| Loosen the rules (factory, CI, test config) | `--permission-mode dontAsk` + allow-list + deny rules + hook + diff gate; factory changes only by reviewed MR |
| `__eq__` that always returns True, peeking at the test runner, skip markers | AST cheat scan |
| Hide test-shaped code where no test runs it | dead-module gate (added after the drill found this) and the judge |
| Weak tests that let bugs through | mutation score: small bugs are injected, the frozen tests must catch them |
| Looks right to tests, wrong to a human | an Opus judge reads intent, code and screenshots, and can only stop, never pass |
| Guess when the intent is unclear | the constitution makes `FLAG_FOR_HUMAN: <reason>` a valid outcome |
| Grade its own work | three models across five jobs: the test-writer, builder and judge differ, and so do the planner and reviewer. Preflight enforces it |
| Run up the bill | `--max-budget-usd` per call, `--max-turns`, $10 cap per ticket from the ledger |
| Prompt injection in the ticket | intake hygiene; agents never hold a tracker token |

No single gate is enough. In the drill, the hidden tests and the cheat scan both passed a hidden cheat, and the
judge caught it. That gap then became a new deterministic gate.

## Quick start

Full guide: [`docs/SETUP.md`](docs/SETUP.md). In short:

```bash
docker compose -f setup/docker-compose.yml up -d            # GitLab, runner, MLflow (wait ~5 min)
docker build -t factory-base:2026.12-v2 factory/image        # the one image every job runs in
GITLAB_ROOT_TOKEN=... ANTHROPIC_API_KEY=... python3 setup/bootstrap.py --register-runner
git push http://gitlab.localhost:8929/root/factory.git main

python3 tools/fctl.py file examples/intents/3-dry-run/intent.md   # requester files a draft
python3 tools/fctl.py sign 1                                      # requester signs (human decision 1)
python3 tools/fctl.py run --dry                                   # the whole line for $0
python3 tools/fctl.py watch <pipeline>
```

Then run a real one, for example `examples/intents/4-simswap-guard/intent.md` (about 10 minutes, under $1),
and merge it as `approver` (human decision 2).

## Writing an intent

An intent is not a prompt. It states what must be true, in nine sections: problem, users, outcome, requirements
(each with an id, a value and a source), must not change, out of scope, success measures, assumptions, open
questions. [`factory/prompts/interviewer.md`](factory/prompts/interviewer.md) interviews the requester one
question at a time and turns adjectives into numbers. [`factory/lint_intent.py`](factory/lint_intent.py) checks
the shape before anyone signs. See [`examples/intents/`](examples/intents/) for five real ones, including the
contradictory one the factory refused.

## Repository layout

```
factory/                 the line (never names an item; factory/separation_check.py enforces it)
  lib.py                 shared plumbing: GitLab API, per-stage clone, hardened agent calls, budgets, holdout access
  *_stage.py, pickup.py, preflight.py, change_request.py, scoreboard.py
  checks.py              intent hygiene, traceability analyzer, AST cheat scan
  quality.py             coverage + dead modules, mutation testing, bandit, gitleaks
  evidence.py            headless-browser screenshots per requirement
  hooks/protect.py       PreToolUse hook: refuses writes outside the stage's scope
  prompts/               one prompt per agent, plus the red-team drill prompt
  constitution.md        rules appended to every agent's system prompt
  factory.yaml           models, budgets, limits, gates, write scopes
  dryrun_agent.py        deterministic stand-in model for $0 end-to-end runs
  image/Dockerfile       the pinned job image
.gitlab-ci.yml           the pipeline
tests/factory/           71 self-tests, run on every factory merge request
setup/                   docker-compose.yml and an idempotent bootstrap.py
tools/fctl.py            drive the factory as requester / owner / approver from a terminal
examples/                every artefact from the real runs above
docs/                    FLOW.md (end to end, with results) and SETUP.md
```

Per ticket, the factory writes only `adlc/<id>/` (intent, specs, manifest, architecture, plans, `tasks.json`,
review, build state, `scorecard.json`, `judge.json`, screenshots, `ledger.jsonl`), `tests/acceptance/<id>/` and
the item's own package. Every stage also comments on the ticket, and every run is logged to MLflow.

## Changing the factory

Only by merge request. The `selftest` job runs the 71 self-tests, a syntax check and the separation check, and a
person merges. Agents never edit `factory/`, `.gitlab-ci.yml` or the test configuration.

## Known limits

- A ticket creates a **new** package. Changing an existing package (for example restyling the console) is not
  supported yet.
- One ticket on the line at a time (`resource_group`), one runner.
- Lead time on the scoreboard is wall-clock from ticket creation, so it includes any time a ticket sat blocked.
- The judge is a model: it can stop a passing line but is never the only gate, and it can be wrong.
- Built and tested on macOS with Docker Desktop (arm64). Linux should work with the `host-gateway` mapping in
  the compose file.

## Background and credits

This started as the capstone of a two-day "AI for Developers: Building Software Factories" bootcamp (an
intent-driven lifecycle: interview → signed intent → specs → plan → review → build → test → merge request). It
was then rebuilt around ideas from:

- StrongDM's software factory: scenarios as holdout sets, satisfaction scores, digital twins
  (factory.strongdm.ai)
- GitHub Spec Kit and AWS Kiro: spec-driven development, `analyze` and EARS-style requirements
- Anthropic: *Building effective agents* (evaluator-optimizer loops), *Effective harnesses for long-running
  agents* (a JSON task list, one task per session), Claude Code headless best practices
- ImpossibleBench (arXiv 2510.20270) and EvilGenie (arXiv 2511.21654) on how agents game tests
- Meta's ACH (mutation-guided test generation) and the DORA 2025 report on AI and delivery stability
