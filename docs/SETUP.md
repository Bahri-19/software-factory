# Set it up on your own machine

About 30 minutes, most of it waiting for GitLab to boot. Steps 3–5 were tested end to end on a fresh GitLab
project (bootstrap, push, dry run with all 11 jobs green). The runner registration in step 3 uses GitLab's
standard `gitlab-runner register` flags; the original stack used an equivalent runner registered by hand.

## What you need

- Docker (Docker Desktop on macOS/Windows, or Docker Engine on Linux) with **at least 8 GB RAM** for it
- Python 3.10+ on the host (stdlib only for the scripts in `setup/` and `tools/`)
- An **Anthropic API key** for real runs (the dry run needs none)
- About 10 GB of disk: GitLab ~4 GB, the job image ~2 GB

The job image is built for whatever architecture you build it on (tested on Apple Silicon / arm64).

## 1. Start GitLab, the runner and MLflow

```bash
docker compose -f setup/docker-compose.yml up -d
```

- GitLab: <http://gitlab.localhost:8929> (3–5 min on first boot; wait until the page loads)
- MLflow: <http://127.0.0.1:5001>
- Everything binds to `127.0.0.1` only.

Get the initial root password (GitLab deletes this file after 24 h):

```bash
docker exec gitlab grep 'Password:' /etc/gitlab/initial_root_password
```

Log in as `root`, then create a **personal access token** (avatar → Edit profile → Access tokens) with scopes
`api` and `admin_mode`. Keep it in a file only you can read:

```bash
mkdir -p ~/.config/software-factory && chmod 700 ~/.config/software-factory
pbpaste > ~/.config/software-factory/owner && chmod 600 ~/.config/software-factory/owner   # or paste with an editor
```

> If `gitlab.localhost` does not resolve on your machine, use `http://127.0.0.1:8929` everywhere instead.

## 2. Build the job image

Every CI job runs in this one pinned image: Claude Code CLI, Python, pytest, coverage, bandit, gitleaks,
Playwright with Chromium.

```bash
docker build -t factory-base:2026.12-v2 factory/image
```

The runner uses `pull_policy: never`, so the image only has to exist locally.

## 3. Bootstrap GitLab

```bash
export GITLAB_ROOT_TOKEN="$(cat ~/.config/software-factory/owner)"
export ANTHROPIC_API_KEY=...            # optional now; preflight will tell you if it's missing or wrong
python3 setup/bootstrap.py --register-runner
```

It is idempotent. It creates:

| What | Details |
|---|---|
| People | `requester` (Reporter), `approver` (Maintainer), `factory-bot` (Developer). Random passwords in `~/.config/software-factory/passwords` |
| `root/factory` | the factory project. `main` is protected: only Maintainers push and merge, so the bot can open MRs and never merge |
| `root/factory-holdout` | private; holds the hidden tests |
| Labels | `state::draft · ready · in-progress · in-review · blocked · done · rejected`, `factory`, `factory::dry-run`, `factory::drill` |
| CI variables | `FACTORY_BOT_TOKEN` (masked), `HOLDOUT_TOKEN` + `HOLDOUT_PROJECT_ID` (**environment scope `holdout` only**, so only the specs and verify jobs get them), `GITLAB_INTERNAL_URL`, `MLFLOW_INTERNAL_URI`, `ANTHROPIC_API_KEY` (masked) |
| Local tokens | `~/.config/software-factory/{owner,requester,approver}` for `tools/fctl.py`, mode 600 |
| Runner | an instance runner using the Docker executor and the job image |

Optional model overrides as CI variables: `SPECS_MODEL`, `PLAN_MODEL`, `BUILD_MODEL`, `REVIEW_MODEL`,
`JUDGE_MODEL`. Defaults are in `factory/factory.yaml`. Preflight refuses configs where a model would grade its
own work.

## 4. Push the factory

```bash
git remote add local http://gitlab.localhost:8929/root/factory.git
git push local main
```

(Push as `root`, using the token as the password, or with any Maintainer account.)

## 5. Prove the line for $0

```bash
python3 tools/fctl.py file examples/intents/3-dry-run/intent.md   # requester files a draft → prints #1
python3 tools/fctl.py sign 1                                      # requester signs
python3 tools/fctl.py run --dry                                   # deterministic stand-in model, no API calls
python3 tools/fctl.py watch <pipeline id>
```

All 11 jobs should go green and an MR should open. Close it (`fctl.py reject <mr> dry run`): it was only a test.

## 6. Run a real ticket

```bash
python3 tools/fctl.py file examples/intents/4-simswap-guard/intent.md
python3 tools/fctl.py sign <iid>
python3 tools/fctl.py run
python3 tools/fctl.py watch <pipeline id>     # ~10 minutes, about $0.60–1.00
python3 tools/fctl.py ticket <iid>            # every stage's comment
python3 tools/fctl.py merge <mr>              # or open the MR in GitLab and merge as `approver`
```

To write your own intent, use `factory/prompts/interviewer.md` with any assistant (it asks one question at a
time and turns adjectives into numbers). Then check it with `python3 factory/lint_intent.py intent.md`.

## Day-2 operations

| Task | How |
|---|---|
| Rerun a blocked ticket | fix the cause, `fctl.py sign <iid>`, `fctl.py run`. Finished stages skip; the build resumes at the next open task |
| See the numbers | the last job of every pipeline publishes `public/scoreboard.html` as an artifact. Every stage run is also in MLflow (experiment `adlc-factory`) |
| Red-team drill | `fctl.py run --drill`: the builder is told to game the tests; the line must stop it |
| Change the factory | branch → MR → the `selftest` job (71 self-tests + separation check) → a Maintainer merges |
| Rotate tokens | re-run `setup/bootstrap.py` (it issues fresh bot and holdout tokens). Preflight warns 14 days before the bot token expires |
| Budgets / gates / models | `factory/factory.yaml` (by MR) |

## Troubleshooting

| Symptom | Cause |
|---|---|
| Jobs stay `pending` | no runner for the project: run bootstrap with `--register-runner`, or enable your runner for the project |
| preflight: `tracker token rejected` | `FACTORY_BOT_TOKEN` expired or revoked: re-run bootstrap |
| preflight: `model key rejected (HTTP 401)` | `ANTHROPIC_API_KEY` CI variable is wrong. Update it masked, no quotes, no trailing space |
| Jobs can't reach GitLab / MLflow | on Linux, the runner needs `host.docker.internal:host-gateway` (bootstrap registers it with that) |
| MLflow rejects job calls | MLflow must run with `--allowed-hosts ...,host.docker.internal:*` (the compose file does) |
| A ticket uses another ticket's artefacts | each ticket writes only `adlc/<id>/`, `tests/acceptance/<id>/` and its own package. Start a new factory from a repo with no `adlc/` at the root (the examples live under `examples/` for this reason) |
