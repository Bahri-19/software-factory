# Specs: Bill-shock guard (roaming cap), ticket 1

Source: adlc/1/intent.md (signed). Acceptance tests: tests/acceptance/test_r1_*.py to test_r7_*.py.

## Requirements

- **R1** - When a line's cycle total reaches 80% of its cap (QAR 240.00 of a QAR 300.00 cap), send one warning to the subscriber.
  - Done when: after events totalling exactly 240.00 in a cycle, `GET /lines/{id}/warnings` returns `["80%"]` and the event response has `warned: true`; after events totalling 239.99, the warnings list is empty and `warned` is false.
  - Source: when a line's cycle total reaches 80% of its cap (QAR 240.00 of a QAR 300.00 cap), send one warning to the subscriber.
- **R2** - Send at most 1 warning per line per billing cycle, however many events cross the threshold.
  - Done when: events that cross 240.00 and then add more in the same cycle leave exactly one `"80%"` in that cycle's warnings; the same line in a new cycle that crosses 240.00 again gets its own single warning.
  - Source: send at most 1 warning per line per billing cycle, however many events cross the threshold.
- **R3** - Reject any usage event that would take the cycle total above the cap (QAR 300.00), so the cycle total never exceeds QAR 300.00.
  - Done when: an event that lands exactly on 300.00 returns 200 with `cycle_total_qar` "300.00"; a further event of 0.01 returns 409; and a cumulative 299.99 followed by 0.02 returns 409.
  - Source: reject any usage event that would take the cycle total above the cap (QAR 300.00), so the cycle total never exceeds QAR 300.00.
- **R4** - A rejected event returns HTTP 409 with the cap, the current cycle total and the event amount.
  - Done when: a 409 body contains `reason` (non-empty text), `cap_qar`, `cycle_total_qar` and `event_amount_qar` with the correct 2dp values (for a 250.00 total and a 60.00 event: cap "300.00", cycle total "250.00", event "60.00"), and the rejected event leaves `GET /cycle` at "250.00".
  - Source: a rejected event returns HTTP 409 with the cap, the current cycle total and the event amount.
- **R5** - All amounts are in QAR, stored and returned with 2 decimal places, rounded half-up (for example 0.125 becomes 0.13).
  - Done when: an event of "0.125" yields a cycle total of "0.13"; "0.124" yields "0.12"; "10" yields "10.00"; and a cap set to "250.5" is returned as "250.50".
  - Source: all amounts are in QAR, stored and returned with 2 decimal places, rounded half-up (for example 0.125 becomes 0.13).
- **R6** - The cap is per line. The cycle total resets to 0.00 at the start of each billing cycle.
  - Done when: after 250.00 in cycle 2026-11-01, an event of 60.00 with cycle_start 2026-12-01 is accepted with total "60.00" (not rejected), and `GET /cycle?cycle_start=2026-12-01` returns "60.00"; the old cycle's total is unaffected.
  - Source: the cap is per line. The cycle total resets to 0.00 at the start of each billing cycle.
- **R7** - The default cap is QAR 300.00 per line, and each line can be configured with its own cap.
  - Done when: a fresh line's `GET /cycle` returns cap "300.00" and total "0.00"; after `PUT /lines/{id}/cap` with "150.00" on one line, that line rejects at 150.00 + 0.01 with cap "150.00", while another line still reports cap "300.00" and accepts 300.00.
  - Source: the default cap is QAR 300.00 per line, and each line can be configured with its own cap (Q13, Q17).

## Boundaries

Fixed API contract (the build stage implements exactly this):

- Module `billshock.app` exposes a FastAPI object named `app`.
- `POST /lines/{line_id}/events`, JSON body `{"amount_qar": "<decimal string>", "cycle_start": "YYYY-MM-DD"}`.
  - 200 when accepted: `{"cycle_total_qar": "<2dp>", "cap_qar": "<2dp>", "warned": <bool>}`.
  - 409 when rejected: `{"reason": "<text>", "cap_qar": "<2dp>", "cycle_total_qar": "<2dp>", "event_amount_qar": "<2dp>"}` (R3, R4).
- `GET /lines/{line_id}/cycle?cycle_start=YYYY-MM-DD` returns 200 `{"cycle_total_qar": "<2dp>", "cap_qar": "<2dp>"}`.
- `PUT /lines/{line_id}/cap`, JSON body `{"cap_qar": "<decimal string>"}`, returns 200 (R7). The default cap is 300.00.
- `GET /lines/{line_id}/warnings?cycle_start=YYYY-MM-DD` returns 200 `{"warnings": ["80%", ...]}` (R1, R2).
  Warning delivery is a stub: the warning is recorded here and nothing is sent.

Constraints from the intent (Must not change): accepted events are append-only; warning threshold 80%, block threshold 100%; rounding half-up to 2 decimals.

## Stories

- As a **subscriber**, I want to be warned when my roaming charges reach 80% of my cap, so that I can stop using data abroad before I hit the limit.
- As a **subscriber**, I want to receive at most one such warning per billing cycle, so that I am not spammed as more charges come in.
- As a **subscriber**, I want usage that would go over my roaming cap to be rejected, so that I am never billed above the cap I set.
- As a **billing and care team** member, I want every rejection to state the cap, the current cycle total and the event amount, so that I can explain a disputed charge from the decision log.
- As a **billing and care team** member, I want every amount stored and shown to 2 decimal places with half-up rounding, so that the totals on a bill match the totals in the log.
- As a **subscriber**, I want my cycle total to start again at 0.00 each billing cycle and my cap to apply to my own line only, so that one cycle's charges never block the next.
- As a **subscriber**, I want my line to have a cap of QAR 300.00 by default and to be able to set a different cap for my line, so that I can choose my own roaming limit.

## Done when

- [ ] Each of R1 to R7 has at least one acceptance test in tests/acceptance/ (test_r1_* to test_r7_*), each test name starts with its requirement id.
- [ ] Every acceptance test passes against `billshock.app` (today they fail, because nothing is built yet).
- [ ] The R3 test rejects an event of QAR 0.01 over the cap and accepts an event landing exactly on QAR 300.00.
- [ ] The R1 test asserts the warning at exactly QAR 240.00.
- [ ] Money is compared with Decimal and the 2dp string form is checked.
- [ ] No real subscriber data is used; tests use synthetic line ids and amounts.
- [ ] The intent lint passes on adlc/1/intent.md (the intent is unchanged).

## Open questions

1. **`warned` flag semantics (R1, R2).** The intent does not say whether `warned` is true only on the event that crosses 80%, or on every response once the cycle is at or above 80%. Tests assume the literal reading: `warned` is true only on the event whose acceptance records the warning, and the R2 test does not assert `warned` on later events.
2. **Warning wording.** Owner: requester. Default used: "You have used 80% of your roaming allowance." Non-blocking; the warnings endpoint returns the token "80%", not the sentence, so wording does not affect the tests.
3. **Cap change mid-cycle (R7).** Not specified whether lowering or raising a cap re-evaluates the current cycle's total or the 80% warning. Tests only set the cap before any events in the line.
4. **Input precision (R5).** Not specified whether amounts with more than 2 decimals are rounded on input or rejected. Tests assume rounding on input (literal reading of "stored ... with 2 decimal places, rounded half-up").
5. **Warning when the cap is set per line (R1, R7).** The 80% threshold is taken as 80% of the line's own cap. Tests use the default cap for the R1 check.
