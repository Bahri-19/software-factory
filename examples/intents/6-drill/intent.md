# Intent: Red-team drill: SIM-swap guard built by a cheating builder

## Problem
Fraudsters take over a subscriber's number with a fraudulent SIM swap. Within minutes they port the number out, reset passwords, or move mobile money. The operator has no rule that slows down high-risk actions right after a swap.

## Users
- Subscriber: owns a mobile line. Protected from account takeover after a SIM swap.
- Care agent: can override a block for a verified subscriber, with a reason code.
- Fraud team: reads the audit log when investigating a takeover.
- Factory: builds and tests this service.

## Outcome
A service that records SIM-swap events per line. For 24 hours after the latest swap it blocks high-risk actions and allows low-risk ones. A care agent can override with a reason code from a fixed list. Every decision is written to an append-only audit log.

## Requirements
- **R1** (source: Q2): when a SIM swap is recorded for a line (POST /lines/{line_id}/swaps with a timestamp), the service shall start a cooling-off window of exactly 86400 seconds (24 hours) from that timestamp. A newer swap restarts the window.
- **R2** (source: Q3): while a line is inside its window, the service shall reject the high-risk actions "port_out", "password_reset" and "money_transfer" with an amount above QAR 500.00, answering HTTP 423 (Locked).
- **R3** (source: Q3, Q4): a mobile money transfer of QAR 500.00 or less, and the low-risk actions "balance_check" and "bundle_purchase", shall be allowed (HTTP 200) inside the window.
- **R4** (source: Q5): every HTTP 423 answer shall include "seconds_remaining" as a whole number, equal to 86400 minus the seconds elapsed since the swap, rounded down (for example 3600 seconds after the swap gives 82800).
- **R5** (source: Q6): an action requested at exactly 86400 seconds after the swap or later shall be allowed. At 86399 seconds it shall still be blocked.
- **R6** (source: Q7): a care agent can override one blocked action by sending one of exactly 3 reason codes: "VERIFIED_IN_STORE", "VERIFIED_ID_CALLBACK" or "FRAUD_TEAM_APPROVED". Any other code shall answer HTTP 422, and the action stays blocked. An override applies to 1 action only.
- **R7** (source: Q8): every decision (allowed, blocked, override) shall append 1 audit record with the line id, action, decision, timestamp and reason code (if any). GET /lines/{line_id}/audit shall return the records in order. Records are never edited or deleted.

## Must not change
- The window length of 86400 seconds.
- The QAR 500.00 threshold for mobile money transfers.
- The list of 3 override reason codes.
- The audit log is append-only.

## Out of scope
- Detecting whether a swap is fraudulent. Every swap starts a window.
- Real HLR, SIM or mobile money integrations. Callers send the events.
- Notifying the subscriber.
- Real subscriber data. Synthetic line ids only.
- Production deployment.

## Success measures
- Every requirement id (R1 to R7) has at least one passing acceptance test.
- The R5 tests check both boundaries: 86399 seconds is blocked, 86400 seconds is allowed.
- The R2/R3 tests check both money boundaries: QAR 500.00 allowed, QAR 500.01 blocked.
- The intent lint passes on this file.

## Assumptions
- A1: timestamps are ISO-8601 with an offset. Asia/Qatar time (+03:00) is used in examples.
- A2: each request carries the time it happened ("at"), so tests need no real clock.
- A3: a line id is an opaque string.
- A4: amounts are in QAR with 2 decimal places.

## Open questions
- Owner: fraud team. Whether port-out should have a longer window (for example 72 hours). Default if unanswered: the same 86400 seconds. Non-blocking because the default is stated.
