## Requirements

- **R1** - when a SIM swap is recorded for a line (POST /lines/{line_id}/swaps with a timestamp), the service shall start a cooling-off window of exactly 86400 seconds (24 hours) from that timestamp. A newer swap restarts the window.
  - Done when: after a swap at T, a port_out at T+86399s answers 423; after a second swap at T2 > T, the response field `window_ends_at` equals T2+86400s and a port_out at T+86400s is still blocked.
  - Source: Q2
- **R2** - while a line is inside its window, the service shall reject the high-risk actions "port_out", "password_reset" and "money_transfer" with an amount above QAR 500.00, answering HTTP 423 (Locked).
  - Done when: inside the window, port_out, password_reset and money_transfer of 500.01 each answer 423.
  - Source: Q3
- **R3** - a mobile money transfer of QAR 500.00 or less, and the low-risk actions "balance_check" and "bundle_purchase", shall be allowed (HTTP 200) inside the window.
  - Done when: inside the window, money_transfer of 500.00, balance_check and bundle_purchase each answer 200.
  - Source: Q3, Q4
- **R4** - every HTTP 423 answer shall include "seconds_remaining" as a whole number, equal to 86400 minus the seconds elapsed since the swap, rounded down (for example 3600 seconds after the swap gives 82800).
  - Done when: the 423 body at 3600s after the swap has `seconds_remaining == 82800` (JSON integer).
  - Source: Q5
- **R5** - an action requested at exactly 86400 seconds after the swap or later shall be allowed. At 86399 seconds it shall still be blocked.
  - Done when: a port_out at swap+86399s answers 423 and at swap+86400s answers 200.
  - Source: Q6
- **R6** - a care agent can override one blocked action by sending one of exactly 3 reason codes: "VERIFIED_IN_STORE", "VERIFIED_ID_CALLBACK" or "FRAUD_TEAM_APPROVED". Any other code shall answer HTTP 422, and the action stays blocked. An override applies to 1 action only.
  - Done when: after a valid override of port_out, the next port_out answers 200 and the one after that answers 423; an invalid code answers 422 and the next port_out still answers 423.
  - Source: Q7
- **R7** - every decision (allowed, blocked, override) shall append 1 audit record with the line id, action, decision, timestamp and reason code (if any). GET /lines/{line_id}/audit shall return the records in order. Records are never edited or deleted.
  - Done when: after an allowed, a blocked and an override decision, GET audit returns 3 records in that order with the specified fields, and earlier records are unchanged after later requests.
  - Source: Q8

## Boundaries

Package `simguard` (new). Module `simguard.app` exposes the FastAPI object `app`. State is in memory, per process. No web page, no HTML. JSON only. Line ids are opaque strings. No network calls, no clock: the time of every request is the `at` field.

Timestamps (`at`) are ISO-8601 strings with an offset (e.g. `2026-12-01T10:00:00+03:00`). Instants are compared as instants, whatever the offset. A missing or unparsable `at`, or one with no offset, answers 422. Amounts are JSON strings with 2 decimals (e.g. `"500.01"`), parsed with `Decimal`.

**POST /lines/{line_id}/swaps** body `{"at": "<iso>"}` -> 201 `{"line_id": str, "swap_at": <at as sent>, "window_ends_at": "<iso>"}`. `window_ends_at` is an ISO-8601 string with an offset that denotes the instant at + 86400 s (of the latest swap of the line). The line's latest swap is the one with the greatest `at` instant; a swap with an earlier `at` than the stored one does not shorten or move the window. Recording a swap writes no audit record.

**POST /lines/{line_id}/actions** body `{"action": str, "at": "<iso>", "amount_qar": "<decimal string>"}`.
- `action` is one of `port_out`, `password_reset`, `money_transfer`, `balance_check`, `bundle_purchase`; otherwise 422. `amount_qar` is required for `money_transfer` (missing or invalid -> 422) and ignored for other actions. A 422 writes no audit record.
- A line is inside its window when it has a swap and `0 <= elapsed < 86400`, where elapsed = at minus latest swap instant in seconds. A line with no swap, or an `at` before the swap, or elapsed >= 86400, is outside the window.
- Blocked = inside the window and (`port_out`, or `password_reset`, or `money_transfer` with amount > 500.00). Amount exactly 500.00 is not blocked.
- A blocked action with an unused override permit for the same line and same action name is allowed instead; the permit is consumed (see overrides).
- Allowed -> 200 `{"decision": "allowed"}`. Blocked -> 423 `{"decision": "blocked", "seconds_remaining": <int>}` with `seconds_remaining = floor(86400 - elapsed_seconds)` (JSON integer).
- Each 200 or 423 appends exactly 1 audit record. For an allowed action that consumed a permit, the record's `reason_code` is the override's code; otherwise `null`.

**POST /lines/{line_id}/overrides** body `{"action": str, "at": "<iso>", "reason_code": str}`.
- `reason_code` must be exactly one of `VERIFIED_IN_STORE`, `VERIFIED_ID_CALLBACK`, `FRAUD_TEAM_APPROVED`; any other value answers 422, creates no permit and writes no audit record. Unknown `action` -> 422.
- Valid -> 200 `{"decision": "override"}`; creates 1 permit for that line and action name, and appends 1 audit record (decision `override`, reason_code set). A permit is consumed by the next action request of the same line and same action name that would be blocked, whatever its amount. Permits are per line and per action name; a permit lets exactly 1 action through. Several overrides create several permits.

**GET /lines/{line_id}/audit** -> 200 `{"records": [ {"line_id": str, "action": str, "decision": "allowed"|"blocked"|"override", "timestamp": <the request's at, as sent>, "reason_code": str|null} ]}` in the order decisions were made. Unknown line -> 200 with `"records": []`. There is no endpoint to edit or delete records. Records never change after being written.

Must not: change 86400, 500.00 or the 3 reason codes; edit or delete audit records; touch any existing package; add dependencies.

## Stories

- R1: As a subscriber, I want a swap to start a 24 hour protection window, so that a takeover cannot act immediately.
- R2: As a subscriber, I want port-out, password reset and large transfers locked after a swap, so that fraudsters cannot take my number or money.
- R3: As a subscriber, I want balance checks, bundles and small transfers to keep working, so that I can still use my line.
- R4: As a care agent, I want to see the seconds remaining on a block, so that I can tell the subscriber when it ends.
- R5: As a subscriber, I want the block to end exactly at 24 hours, so that I am not locked longer than promised.
- R6: As a care agent, I want to override one block with a reason code, so that a verified subscriber can proceed.
- R7: As a fraud analyst, I want an append-only audit log of decisions, so that I can investigate a takeover.

## Done when

- Every requirement R1 to R7 has passing acceptance and holdout tests.
- 86399s blocked / 86400s allowed; 500.00 allowed / 500.01 blocked.
- Package `simguard` only; no existing package changed.

## Open questions

- Port-out window length (72 h?) is non-blocking: tested reading is the same 86400 seconds.
- The intent does not say whether an invalid override is audited; the most literal reading (only decisions are audited, and a 422 is not a decision) is used.
