# Intent: Care console for the bill-shock guard

## Problem
When a roaming subscriber calls about a high bill, the care agent has no screen to see the line's cycle total against its cap. They cannot add a usage event or change a cap without calling the JSON API by hand, so calls take longer and agents make mistakes.

## Users
- Care agent: a support person on a call with a subscriber. Uses a browser, no technical skills assumed.
- Billing and care team lead: checks that the console shows the same numbers as the billshock service.
- Factory: builds and tests this page.

## Outcome
A single server-rendered web page, served by FastAPI. For one line and one billing cycle it shows the line id, cycle total, cap, percent used and warning state. It has a form to add a usage amount and a form to set the line's cap. All numbers come from the existing `billshock` package, which the console imports and never changes.

## Requirements
- **R1** (source: Q3): when a care agent opens GET /console?line=<id>&cycle_start=<YYYY-MM-DD>, the service shall return HTTP 200 with an HTML page that shows the line id, the cycle total and the cap in QAR with 2 decimal places (for example "QAR 240.00 of QAR 300.00").
- **R2** (source: Q4): the page shall show percent used as cycle total divided by cap times 100, rounded half-up to 1 decimal place (for example QAR 100.00 of QAR 300.00 shows "33.3%").
- **R3** (source: Q5): when percent used is 80.0% or more, the page shall show a banner element with id "warning-banner" and the text "Warning: 80% of the roaming cap reached". Below 80.0% the page shall not contain that element.
- **R4** (source: Q6): when the agent submits the "add usage" form (POST /console/usage) with an amount that keeps the total at or below the cap, the service shall answer with HTTP 303 back to the console page, and the new cycle total shall be shown (for example 240.00 + 60.00 shows "QAR 300.00 of QAR 300.00").
- **R5** (source: Q7): when a submitted amount would take the total above the cap, the page shall answer HTTP 200 with a message element with id "rejected-message" that names the cap, the current cycle total and the event amount in QAR with 2 decimals (for example "Rejected: QAR 0.01 would exceed the cap of QAR 300.00 (current total QAR 300.00)"). The cycle total shall stay unchanged.
- **R6** (source: Q8): when the agent submits the "set cap" form (POST /console/cap) with a positive amount, the service shall store it as that line's cap and redirect with HTTP 303. An amount of 0.00 or less, or text that is not a number, shall answer HTTP 422 with a message element with id "error-message", and the cap shall stay unchanged.

## Must not change
- The `billshock` package. The console imports it and never edits it.
- The billshock rules: warn at 80%, block at 100%, half-up rounding to 2 decimals.
- The existing JSON API routes of billshock.

## Out of scope
- Login, roles and authentication. This is a POC on a local machine.
- JavaScript frameworks, a build step, or CSS frameworks loaded from the internet.
- Searching or listing lines. The agent types the line id.
- Real subscriber data. Synthetic line ids only, for example "line-001".
- Production deployment.

## Success measures
- Every requirement id (R1 to R6) has at least one passing acceptance test.
- UI evidence: one screenshot per requirement id (R1 to R6), saved by the evidence stage and linked in the merge request.
- The R5 test submits QAR 0.01 over the cap and sees the rejection. A submission landing exactly on the cap is accepted.
- No file inside `billshock/` changes in the merge request.
- The intent lint passes on this file.

## Assumptions
- A1: the console runs in the same process as the billshock ledger and shares its in-memory state.
- A2: the agent supplies the billing cycle start date as a query or form field (YYYY-MM-DD).
- A3: plain HTML forms are enough. The page works without JavaScript.

## Open questions
- Owner: requester. Exact page title and colours. Default if unanswered: title "Care console", banner in red. Non-blocking because no requirement depends on it.
