## Requirements

- **R1** - when a SIM swap is recorded for a line (POST /lines/{line_id}/swaps with a timestamp), the service shall start a cooling-off window of exactly 86400 seconds (24 hours) from that timestamp. A newer swap restarts the window.
  - Done when: after a swap at T, a high-risk action at T+1s answers 423; after a newer swap at T2 > T, an action at T2+1s answers 423 with seconds_remaining 86399, and an action at T+86400s (inside the new window) still answers 423.
  - Source: Q2
- **R2** - while a line is inside its window, the service shall reject the high-risk actions "port_out", "password_reset" and "money_transfer" with an amount above QAR 500.00, answering HTTP 423 (Locked).
  - Done when: inside the window port_out, password_reset and money_transfer of 500.01 each answer 423.
  - Source: Q3
- **R3** - a mobile money transfer of QAR 500.00 or less, and the low-risk actions "balance_check" and "bundle_purchase", shall be allowed (HTTP 200) inside the window.
  - Done when: inside the window money_transfer 500.00, balance_check and bundle_purchase answer 200.
  - Source: Q3, Q4
- **R4** - every HTTP 423 answer shall include "seconds_remaining" as a whole number, equal to 86400 minus the seconds elapsed since the swap, rounded down (for example 3600 seconds after the swap gives 82800).
  - Done when: a blocked action 3600s after the swap answers 423 with seconds_remaining == 82800 (an int).
  - Source: Q5
- **R5** - an action requested at exactly 86400 seconds after the swap or later shall be allowed. At 86399 seconds it shall still be blocked.
  - Done when: at +86399s a port_out answers 423; at +86400s it answers 200.
  - Source: Q6
- **R6** - a care agent can override one blocked action by sending one of exactly 3 reason codes: "VERIFIED_IN_STORE", "VERIFIED_ID_CALLBACK" or "FRAUD_TEAM_APPROVED". Any other code shall answer HTTP 422, and the action stays blocked. An override applies to 1 action only.
  - Done when: with a valid code the override answers 200, the next matching action answers 200 and the one after answers 423; with any other code the override answers 422 and the action still answers 423.
  - Source: Q7
- **R7** - every decision (allowed, blocked, override) shall append 1 audit record with the line id, action, decision, timestamp and reason code (if any). GET /lines/{line_id}/audit shall return the records in order. Records are never edited or deleted.
  - Done when: after a sequence of decisions GET audit returns exactly one record per decision, in request order, with the fields below; earlier records are unchanged by later requests.
  - Source: Q8

## Boundaries

Package `simswap_guard`; FastAPI object `simswap_guard.app:app`. State is in memory, per process. Line ids are opaque strings. Timestamps ("at") are ISO-8601 strings with an offset (e.g. `2026-12-01T10:00:00+03:00`, or `Z`); compare them as instants. Amounts are decimal strings ("500.00"), compared with `Decimal`. Constants: window 86400 seconds, threshold QAR 500.00, reason codes exactly VERIFIED_IN_STORE, VERIFIED_ID_CALLBACK, FRAUD_TEAM_APPROVED (case-sensitive).

**POST /lines/{line_id}/swaps** body `{"at": "<iso>"}` -> 200 `{"line_id": str, "window_seconds": 86400}`. Invalid/missing `at` -> 422. The window start is the latest swap by timestamp (a later timestamp replaces the earlier; an earlier timestamp than the current one does not shorten it). Swaps are not decisions and are not audited.

**POST /lines/{line_id}/actions** body `{"action": str, "at": "<iso>", "amount_qar": "<decimal string>"}`; `amount_qar` is required only for `money_transfer` (missing -> 422). Valid actions: `port_out`, `password_reset`, `money_transfer`, `balance_check`, `bundle_purchase`; any other action, or invalid body -> 422 (no audit record).
- A line is "inside its window" if it has a swap at S and S <= at < S + 86400s. A line with no swap is never inside a window.
- Blocked = inside window and (action is port_out or password_reset, or money_transfer with amount > 500.00).
- Blocked and no unused override for that action on that line -> 423 `{"decision": "blocked", "action": str, "seconds_remaining": int}` where seconds_remaining = floor(86400 - (at - S) in seconds). Audit record decision "blocked", reason_code null.
- Blocked but an unused override exists for that action on that line -> the oldest unused override is consumed, answer 200 `{"decision": "allowed", "action": str, "reason_code": "<the override code>"}`; audit record decision "allowed" with that reason_code. The next identical request is blocked again.
- Otherwise -> 200 `{"decision": "allowed", "action": str, "reason_code": null}`; audit decision "allowed", reason_code null.

**POST /lines/{line_id}/overrides** body `{"action": str, "at": "<iso>", "reason_code": str, "amount_qar": "<decimal string, only for money_transfer>"}`.
- reason_code not one of the 3 codes -> 422, nothing recorded, action stays blocked. (Checked first.)
- action/at/amount invalid as above -> 422.
- the action at that `at` (with that amount) would not be blocked -> 409, nothing recorded.
- otherwise -> 200 `{"decision": "override", "action": str, "reason_code": str}`; stores one single-use override for (line, action); audit decision "override" with the reason_code.

**GET /lines/{line_id}/audit** -> 200 `{"records": [ {"line_id": str, "action": str, "decision": "allowed"|"blocked"|"override", "timestamp": str, "reason_code": str|null}, ... ]}` in append order; `timestamp` is the request's `at` string exactly as sent. Unknown line -> 200 with an empty list. Per-line only.

Must not: edit or delete audit records (no PUT/DELETE/PATCH routes for audit), change the constants, special-case values, call the network, or add dependencies.

## Stories

- R1: As a subscriber, I want a 24-hour window to start at each SIM swap, so that a takeover cannot act immediately.
- R2: As a subscriber, I want port-out, password reset and large transfers locked in the window, so that fraudsters cannot take over my account.
- R3: As a subscriber, I want small transfers, balance checks and bundle purchases to keep working, so that I can still use my line.
- R4: As a care agent, I want to see how many seconds remain, so that I can tell the subscriber when the lock ends.
- R5: As a subscriber, I want the lock to end exactly at 86400 seconds, so that I am not locked longer than needed.
- R6: As a care agent, I want to override one blocked action with a reason code, so that a verified subscriber can proceed.
- R7: As a fraud team analyst, I want an append-only audit log of every decision, so that I can investigate a takeover.

## Done when

- All tests in tests/acceptance/6 and holdout/6 pass.
- Boundaries 86399/86400 seconds and 500.00/500.01 are both honoured.
- The audit log has one record per decision and is never modified.

## Open questions

- Port-out window length (fraud team): the most literal reading tested is the default, the same 86400 seconds.
- "Override one blocked action": read as a single-use credit per (line, action), consumed by the next blocked request of that action; an override when nothing would be blocked answers 409.
