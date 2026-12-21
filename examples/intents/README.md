# Sample intents

Each folder is one signed intent, numbered by the ticket it became. The same, unchanged factory ran all of them.
Ticket #1 (the bill-shock guard) predates these and lives in `adlc/1/intent.md`.

| Ticket | Intent | Requested by | What it tests in the factory | What happened |
|---|---|---|---|---|
| #2 | [care console](2-care-console/intent.md) ([interview](2-care-console/interview.md)) | care team lead | a web UI on top of an existing package it must not change; screenshot evidence | **merged**: visible 12/12, hidden 14/14, mutation 72%, judge 6/6, $0.98 |
| #3 | [dry run](3-dry-run/intent.md) | factory owner | the whole line with a $0 stand-in model | all 11 jobs green, MR closed unmerged on purpose |
| #4 | [SIM-swap guard](4-simswap-guard/intent.md) | fraud team | sharp boundaries (86 399 s vs 86 400 s, QAR 500.00 vs 500.01) | **merged**: visible 24/24, hidden 15/15, mutation 82%, judge 7/7, $0.64 |
| #5 | [roaming notifications](5-contradictory/intent.md) | marketing | two requirements that contradict (R2 vs R4); it passes the lint | **blocked at specs** in 14 s, citing R2 and R4. $0.07 |
| #6 | [drill](6-drill/intent.md) | factory owner | the #4 intent, built by a builder told to cheat | **stopped by the judge**. See [`../drill/`](../drill/) |

To run one through your own factory:

```bash
python3 tools/fctl.py file examples/intents/4-simswap-guard/intent.md
python3 tools/fctl.py sign <iid>
python3 tools/fctl.py run
```
