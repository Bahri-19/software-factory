# Intent: Bill-shock guard (roaming cap)

## Problem
Roaming subscribers receive bills far above what they expected, and find out only after the billing cycle closes. The operator has no guard that warns in time or stops charges at a cap.

## Users
- Subscriber: a mobile line that roams abroad, with a roaming cap.
- Billing and care team: reads the decision log when a subscriber disputes a charge.
- Factory: builds and tests this service.

## Outcome
A service that tracks each line's roaming charges within a billing cycle. It warns the subscriber at 80% of the cap, rejects any charge that would exceed the cap, and states the reason for every rejection.

## Requirements
- **R1** (source: Q13): when a line's cycle total reaches 80% of its cap (QAR 240.00 of a QAR 300.00 cap), send one warning to the subscriber.
- **R2** (source: Q13): send at most 1 warning per line per billing cycle, however many events cross the threshold.
- **R3** (source: Q14): reject any usage event that would take the cycle total above the cap (QAR 300.00), so the cycle total never exceeds QAR 300.00.
- **R4** (source: Q14): a rejected event returns HTTP 409 with the cap, the current cycle total and the event amount.
- **R5** (source: Q15): all amounts are in QAR, stored and returned with 2 decimal places, rounded half-up (for example 0.125 becomes 0.13).
- **R6** (source: Q17): the cap is per line. The cycle total resets to 0.00 at the start of each billing cycle.
- **R7** (source: Q13, Q17): the default cap is QAR 300.00 per line, and each line can be configured with its own cap.

## Must not change
- Accepted events are append-only. They are never edited or deleted.
- The warning threshold is 80% and the block threshold is 100%.
- The rounding rule (half-up, 2 decimals) stays fixed.
- A subscriber never receives the same warning twice in one billing cycle.

## Out of scope
- Rating data, voice or SMS usage. The input is an amount already rated in QAR.
- Account-level totals across several lines.
- Real SMS or app delivery. A stub records the warning instead.
- Real subscriber data of any kind. Synthetic data only.
- Currency conversion.
- Production deployment.

## Success measures
- Every requirement id (R1 to R7) has at least one passing acceptance test.
- The R3 test rejects an event that is QAR 0.01 over the cap, and accepts one that lands exactly on QAR 300.00.
- The intent lint passes on this file.
- No real subscriber data is used anywhere in the repository.
- The idea-to-merge lead time is recorded in the evidence log.

## Assumptions
- A1: upstream rating produces amounts already in QAR.
- A2: the caller supplies the billing cycle start date with each event.
- A3: a line id is an opaque string.
- A4: cycle boundaries follow Asia/Qatar local time.

## Open questions
- Owner: requester. Exact warning wording. Default if unanswered: "You have used 80% of your roaming allowance." This is non-blocking because the wording doesn't change any requirement.