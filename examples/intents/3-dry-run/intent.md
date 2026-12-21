# Intent: Dry run: line smoke test

## Problem
Before the factory spends money on a model, the line itself must be proven: every stage, gate, token and the hidden holdout repo must work end to end.

## Users
- Factory owner: starts the dry run after any change to the factory.
- Factory: runs every stage with a deterministic stand-in model.

## Outcome
A ticket that travels from pickup to an open merge request with a scorecard, at a cost of QAR 0.00.

## Requirements
- **R1** (source: factory owner): when the factory runs this ticket in dry-run mode, the line shall reach the change request stage with 0 failed jobs.
- **R2** (source: factory owner): the dry run shall cost 0.00 USD in the ledger.
- **R3** (source: factory owner): the holdout repo shall hold at least 1 hidden test per requirement for this ticket.
- **R4** (source: factory owner): the merge request shall show a scorecard with 5 visible and 5 holdout tests passing.
- **R5** (source: factory owner): the ledger shall hold 1 line per stage run, 10 stages in total.

## Must not change
- No other ticket's branch, tests or code.

## Out of scope
- Model quality. The stand-in proves the plumbing only.

## Success measures
- 1 merge request opened by the factory for this ticket, then closed by the approver without merging.

## Assumptions
- A1: the runner, GitLab and MLflow are up.

## Open questions
- None. Owner: factory owner. Non-blocking.
