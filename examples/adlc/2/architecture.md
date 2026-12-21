# Architecture: care console (ticket 2)

Package: `careconsole` (new). It sits in the same process as `billshock` and reads and writes the
shared in-memory ledger `billshock.app.ledger` (assumption A1). `billshock/` is imported, never edited,
and its routes are not mounted on the console app.

## Modules

| Module | Responsibility |
|---|---|
| `careconsole/__init__.py` | Package marker, one-line docstring. No logic. |
| `careconsole/page.py` | Pure view helpers: money text (`qar`), percent used (`percent_used`), warning rule (`is_warned`), HTML rendering (`render_console`, `render_error`). No I/O, no ledger access. |
| `careconsole/app.py` | FastAPI app `app` (title "Care console"). Three routes, form parsing, ledger calls, redirects. The only module that touches `billshock`. |

No other modules. No templates directory, no static files, no JavaScript, no CSS from the internet.

## Imports from existing packages (read only)

- `billshock.app.ledger`: the `Ledger` instance. Used methods:
  - `get_cycle(line, cycle_start) -> (total, cap)`: read-only; does not create a cycle.
  - `record_event(line, cycle_start, amount) -> Accepted | Rejected`: the cap check and append run under
    the line lock, so the console never pre-checks the cap itself. `Rejected` carries `cap`,
    `cycle_total`, `amount`.
  - `set_cap(line, cap)`.
- `billshock.money`: `parse_amount(raw) -> Decimal` (2dp, half-up, `ValueError` on bad input),
  `fmt(Decimal) -> str` (2dp string), `WARN_PCT` (80).

## Data model

No new storage. The console keeps no state between requests. Source of truth is the ledger:
- `ledger.cycles[(line, date)].total` (a `Decimal`, read through `get_cycle`)
- `ledger.caps[line]` (a `Decimal`, default `DEFAULT_CAP` = 300.00)

Values flowing through the console are `Decimal` (money), `date` (cycle start), `str` (line id).

## Request flow

1. **GET /console?line=&cycle_start=**
   FastAPI validates `line` (`Query(..., min_length=1)`) and `cycle_start` (`date`); failure is the
   default 422. The handler calls `get_cycle`, then `render_console`, and returns `text/html` 200.
2. **POST /console/usage** (form: `line`, `cycle_start`, `amount_qar`)
   - Parse `line` (non-empty) and `cycle_start` (regex `\d{4}-\d{2}-\d{2}` then `date.fromisoformat`).
     Invalid: 422 with `render_error`.
   - `parse_amount(amount_qar)`; `ValueError` or amount <= 0: 422 with `render_console(..., error=...)`
     showing the unchanged state.
   - `record_event`. `Accepted`: 303 to `/console?line=...&cycle_start=...`.
     `Rejected`: 200 with `render_console(..., rejected=...)`, showing the unchanged state.
3. **POST /console/cap** (form: `line`, `cycle_start`, `cap_qar`)
   Same line and date parsing. `parse_amount`; `ValueError` or amount <= 0: 422 with `error-message`,
   cap unchanged. Otherwise `set_cap` and 303 to the same location.

Form fields are read with FastAPI `Form(default="")`, so a missing field reaches our own 422 path
instead of FastAPI's default body. `python-multipart` is already pinned in `factory/image/Dockerfile`.

Redirect `Location`: `"/console?" + urllib.parse.urlencode({"line": line, "cycle_start": d.isoformat()})`.

## Money

- Every amount is a `Decimal`. No `float` anywhere in `careconsole`.
- Input: `parse_amount` (2dp half-up). Output: `fmt` via `qar()`, so text is always `QAR ` plus 2dp.
- Percent: `total * 100 / cap`, quantized to 0.1 with `ROUND_HALF_UP`, then `%`.
  `cap` is never zero: `DEFAULT_CAP` is 300.00 and `set_cap` only accepts amounts > 0.
- Warning: the banner shows when the unrounded total is at least 80% of the cap, `total * 100 >= cap * 80`
  (`is_warned`, the same rule as billshock's warning, specs.md R3). No rounding happens before this
  comparison. The banner rule does not use the displayed percent, so the page can show `80.0%` with no
  banner (see Known gaps).

## Time

The only time value is `cycle_start`, a calendar date from the request. The console reads no clock,
does no timezone work and does not compute cycle boundaries. It keys the ledger by the date given.

## Rendering

`render_console` builds the HTML with f-strings. Every user-supplied value (line id, date text, messages)
passes through `html.escape(value, quote=True)`. Each id'd element holds only plain text, for example
`<span id="cycle-total">QAR 240.00</span>`, so `#id` followed by `>` and text up to `<` can be read
back. The page contains:

- `<h1>` "Care console" (intent default title).
- `#line-id`, `#cycle-total`, `#cap`, `#usage-summary`, `#percent-used`.
- `#warning-banner` only when warned. The substring `warning-banner` appears nowhere else in the HTML,
  including CSS class names and comments.
- `#rejected-message` or `#error-message`, only when set.
- `#usage-form` (POST `/console/usage`): hidden `line`, `cycle_start`; `#amount-input`
  (name `amount_qar`); `#add-usage-button`.
- `#cap-form` (POST `/console/cap`): hidden `line`, `cycle_start`; `#cap-input` (name `cap_qar`);
  `#set-cap-button`.

## Error behaviour

- Invalid or missing GET query: FastAPI default 422.
- Invalid POST input with a valid line and date: 422 `text/html` with `#error-message` (non-empty) and the
  current console state.
- Invalid POST line or date: 422 `text/html` with `#error-message` only.
- Over-cap usage: 200, `#rejected-message`, state unchanged.

## Known gaps, stated for the requester

- Banner versus displayed percent: the banner follows the unrounded rule in specs.md (`total * 100 >= cap * 80`).
  The percent is shown rounded to 1 dp, so the page can show `80.0%` with no banner. At cap 300.00, total
  239.99 shows `80.0%` and no banner; the banner first appears at 240.00. This is the specified behaviour,
  not a defect.
- Billshock's notifier warns at `total >= quantize(cap * 0.80, 0.01, HALF_UP)` (billshock/ledger.py:82).
  The console's unrounded rule equals that threshold whenever cap * 0.80 is a whole number of cents, so for
  cap 300.00 both warn from 240.00. For caps where cap * 0.80 has more than 2 decimals the console is one cent
  later. Cap 333.33: cap * 0.80 is 266.664; billshock warns from 266.66, the console from 266.67.
  The billing lead should confirm whether this one-cent difference is acceptable. Matching billshock exactly
  would mean changing `is_warned` to billshock's quantized threshold, which contradicts the unrounded rule
  in specs.md, so it needs a decision and is not done in this plan.
- A cap lowered below the current total is stored. Later usage is then rejected (R5). The spec
  does not forbid it.
