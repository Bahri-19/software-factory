## Requirements

- **R1** - when a care agent opens GET /console?line=<id>&cycle_start=<YYYY-MM-DD>, the service shall return HTTP 200 with an HTML page that shows the line id, the cycle total and the cap in QAR with 2 decimal places (for example "QAR 240.00 of QAR 300.00").
  - Done when: GET /console?line=L&cycle_start=2026-12-01 is 200 and `#line-id` is "L" and `#usage-summary` is "QAR 240.00 of QAR 300.00" for a line with 240.00 recorded.
  - Source: Q3
- **R2** - the page shall show percent used as cycle total divided by cap times 100, rounded half-up to 1 decimal place (for example QAR 100.00 of QAR 300.00 shows "33.3%").
  - Done when: `#percent-used` is "33.3%" for total 100.00, cap 300.00.
  - Source: Q4
- **R3** - when percent used is 80.0% or more, the page shall show a banner element with id "warning-banner" and the text "Warning: 80% of the roaming cap reached". Below 80.0% the page shall not contain that element.
  - Done when: total 240.00 of 300.00 has `#warning-banner` with that text; total 239.00 has no `warning-banner` in the HTML.
  - Source: Q5
- **R4** - when the agent submits the "add usage" form (POST /console/usage) with an amount that keeps the total at or below the cap, the service shall answer with HTTP 303 back to the console page, and the new cycle total shall be shown (for example 240.00 + 60.00 shows "QAR 300.00 of QAR 300.00").
  - Done when: POST /console/usage with amount 60.00 on a 240.00 total is 303 to /console?..., and following it shows `#usage-summary` "QAR 300.00 of QAR 300.00".
  - Source: Q6
- **R5** - when a submitted amount would take the total above the cap, the page shall answer HTTP 200 with a message element with id "rejected-message" that names the cap, the current cycle total and the event amount in QAR with 2 decimals (for example "Rejected: QAR 0.01 would exceed the cap of QAR 300.00 (current total QAR 300.00)"). The cycle total shall stay unchanged.
  - Done when: POST /console/usage of 0.01 at total 300.00 is 200 with `#rejected-message` exactly that text and the ledger total still 300.00.
  - Source: Q7
- **R6** - when the agent submits the "set cap" form (POST /console/cap) with a positive amount, the service shall store it as that line's cap and redirect with HTTP 303. An amount of 0.00 or less, or text that is not a number, shall answer HTTP 422 with a message element with id "error-message", and the cap shall stay unchanged.
  - Done when: POST /console/cap 500.00 is 303 and the cap is 500.00; "0.00", "-1", "abc" are 422 with `#error-message` and the cap is unchanged.
  - Source: Q8

## Boundaries

Package `careconsole` (new). Modules: `careconsole/__init__.py`, `careconsole/app.py` exposing `app` (FastAPI). All code lives in this package. The `billshock` package is imported and never edited.

State: the console MUST use the existing ledger object `billshock.app.ledger` (same process, shared in-memory state, A1). Use `ledger.get_cycle(line, cycle_start) -> (total, cap)`, `ledger.record_event(line, cycle_start, amount)` (returns `Accepted` or `Rejected`), `ledger.set_cap(line, cap)`, and `billshock.money.parse_amount` / `fmt`. Do not reimplement caps or totals. The console app must not mount or change the billshock routes.

Money text is `QAR ` + 2-decimal string (`QAR 240.00`).

### GET /console
Query: `line` (string, required), `cycle_start` (YYYY-MM-DD, required). Missing or invalid: FastAPI default 422. Response 200 `text/html`, title "Care console". Elements (each an element with `id="..."` in double quotes whose content is only plain text, no nested tags):
- `#line-id`: the line id.
- `#cycle-total`: e.g. `QAR 240.00`.
- `#cap`: e.g. `QAR 300.00`.
- `#usage-summary`: `QAR <total> of QAR <cap>`, e.g. `QAR 240.00 of QAR 300.00`.
- `#percent-used`: total / cap * 100 rounded half-up (Decimal, ROUND_HALF_UP) to 1 decimal, then `%`, e.g. `33.3%`, `0.0%`, `100.0%`.
- `#warning-banner`: present only when unrounded total >= 80% of cap (billshock rule, total*100 >= cap*80); text exactly `Warning: 80% of the roaming cap reached`. When not warned, the string `warning-banner` must not appear anywhere in the HTML.
- Form `#usage-form` (method post, action `/console/usage`): hidden inputs `line`, `cycle_start`; text input `#amount-input` name `amount_qar`; button `#add-usage-button`.
- Form `#cap-form` (method post, action `/console/cap`): hidden inputs `line`, `cycle_start`; text input `#cap-input` name `cap_qar`; button `#set-cap-button`.
- Reading must not change state.

### POST /console/usage
Form-encoded fields `line`, `cycle_start`, `amount_qar`. Amount parsed with `parse_amount` (half-up 2dp).
- Accepted (total + amount <= cap): 303, `Location` = `/console?line=<urlencoded line>&cycle_start=<date>`.
- Rejected (total + amount > cap): 200 HTML of the same console page (all elements above, showing the unchanged state) plus `#rejected-message` with text `Rejected: QAR <amount> would exceed the cap of QAR <cap> (current total QAR <total>)`. Nothing is recorded. A total landing exactly on the cap is accepted.
- Amount not a number or <= 0: 422 HTML with `#error-message` (non-empty text); nothing recorded.

### POST /console/cap
Form-encoded fields `line`, `cycle_start`, `cap_qar`. Parsed with `parse_amount`.
- Parsed amount > 0: `ledger.set_cap`, 303 to the same `/console?line=...&cycle_start=...` location.
- Parsed amount <= 0 (after 2dp rounding, so "0.004" is 0.00) or not a number: 422 HTML with `#error-message` (non-empty text); cap unchanged.

Must not: add authentication, JavaScript, external CSS or network calls, line search or listing, or change billshock.

## Stories

- R1: As a care agent, I want to open the console for a line and cycle, so that I see its total against its cap.
- R2: As a care agent, I want the percent used, so that I can tell the subscriber how close they are to the cap.
- R3: As a care agent, I want a clear warning banner at 80%, so that I notice a subscriber near the cap.
- R4: As a care agent, I want to add a usage amount from the page, so that I need not call the JSON API by hand.
- R5: As a care agent, I want an over-cap amount refused with the figures shown, so that I can explain why.
- R6: As a care agent, I want to set a line's cap from the page, so that I can fix a wrong cap during the call.

## Done when

- All acceptance and holdout tests for R1 to R6 pass.
- No file in `billshock/` changes.
- Evidence steps in manifest.json produce one screenshot per requirement.

## Open questions

- R3 "80.0% or more": read literally against the unrounded ratio, matching billshock (239.99 of 300.00 shows 80.0% but no banner). Not tested at that boundary.
- Invalid amount on the usage form is not stated in the intent; chosen as 422 with `#error-message`, same as the cap form.
- Title "Care console" and red banner are the intent's defaults.
