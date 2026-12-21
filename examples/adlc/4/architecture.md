# Architecture: SIM-swap cooling-off guard (ticket 4)

Package: `simguard` (new). Existing packages imported: none. `billshock/` is not imported and not changed.
Stack: Python 3.11, FastAPI, Pydantic models that FastAPI provides, `decimal.Decimal`, `datetime`. In-memory
state per process. JSON only, no HTML. No clock: every request carries its time in `at`.

## Modules

| Module | Responsibility |
|---|---|
| `simguard/__init__.py` | Package marker. Empty. |
| `simguard/timing.py` | Constants `WINDOW_SECONDS = 86400`; `parse_instant(text)` (aware ISO-8601 or ValueError); `elapsed_us(at, swap)`; `seconds_remaining(elapsed_us)` (floor). |
| `simguard/money.py` | `LIMIT_QAR = Decimal("500.00")`; `parse_amount(text)` (regex `^\d+(\.\d{1,2})?$`, returns `Decimal` or ValueError). |
| `simguard/store.py` | `Store`: in-memory state guarded by one `threading.Lock`. Holds latest swap instant per line, permit counts per (line, action), append-only audit list per line. |
| `simguard/rules.py` | Pure decision function `decide(...)`. No I/O, no state writes. Returns a `Decision` (outcome, seconds_remaining, reason_code). |
| `simguard/app.py` | FastAPI `app`, request models, the three POST routes and the GET audit route. Only module that performs HTTP and HTTP error mapping. |

Constants that must not change: `WINDOW_SECONDS = 86400`, `LIMIT_QAR = 500.00`, the 3 reason codes
(`VERIFIED_IN_STORE`, `VERIFIED_ID_CALLBACK`, `FRAUD_TEAM_APPROVED`), the 5 action names
(`port_out`, `password_reset`, `money_transfer`, `balance_check`, `bundle_purchase`). Reason codes and action
names live in `simguard/rules.py`.

## Data model (in memory, in `Store`)

- `swaps: dict[str, datetime]`: line id to the greatest `at` instant seen for that line (aware datetime).
- `permits: dict[(str, str), list[str]]`: (line id, action) to a FIFO list of reason codes, one entry per
  unused override. An override appends one entry; a consumed permit is popped.
- `audit: dict[str, list[AuditRecord]]`: line id to an append-only list. `AuditRecord` is a frozen dataclass
  with `line_id`, `action`, `decision`, `timestamp` (the request's `at` string as sent), `reason_code`.
  No method edits or removes an entry.

## Request flow

1. Route in `app.py` validates the body (Pydantic: strings, required fields). Missing `at` or `amount_qar`
   when required, a bad `at`, a bad amount, an unknown action, or an unknown reason code becomes HTTP 422 here,
   before any state is touched.
2. The route calls `Store` methods inside the store lock. The lock covers the whole check-and-write so that a
   permit cannot be consumed twice by concurrent requests.
3. Action route: `rules.decide(...)` takes the line's latest swap, the parsed `at`, the action and the amount.
   If it is blocked and a permit exists for (line, action), the store pops the permit and the outcome becomes
   allowed with that permit's code. The store appends exactly one audit record for the outcome.
4. Responses: 201 for swaps; 200 `{"decision": "allowed"}` or 423 `{"decision": "blocked", "seconds_remaining": N}`
   for actions; 200 `{"decision": "override"}` for overrides; 200 `{"records": [...]}` for audit.
5. An unknown line id on the audit GET returns an empty list. Recording a swap writes no audit record.

## Time

- `at` is an ISO-8601 string with an offset. It is parsed with `datetime.fromisoformat`; a naive value
  (no `tzinfo` or no `utcoffset()`) is rejected with 422.
- Instants are compared as aware datetimes, so offsets are handled by the subtraction itself.
- Elapsed time is an integer count of microseconds: `(at - swap) // timedelta(microseconds=1)`. This avoids
  float rounding at the 86399/86400 boundary.
- Inside the window: `0 <= elapsed_us < WINDOW_SECONDS * 1_000_000`.
- `seconds_remaining = (WINDOW_SECONDS * 1_000_000 - elapsed_us) // 1_000_000` (floor, a Python int).
- `window_ends_at = latest_swap + timedelta(seconds=86400)`, isoformat, keeping the offset of the stored swap.

## Money

- `amount_qar` is a JSON string. It must match `^\d+(\.\d{1,2})?$` (no sign, no exponent, no spaces) and is
  converted with `Decimal`. Anything else is 422.
- Only `money_transfer` reads the amount, and it must be present. Other actions ignore `amount_qar`, even if it
  is malformed.
- Blocked high-risk money transfer: `amount > Decimal("500.00")`. Exactly 500.00 is allowed.

## Decision table (rules.decide)

Let `inside = latest swap exists and 0 <= elapsed_us < window`.
- Not inside: allowed.
- Inside and action in {`port_out`, `password_reset`}: blocked.
- Inside and `money_transfer`: blocked if amount > 500.00, else allowed.
- Inside and `balance_check` or `bundle_purchase`: allowed.
- Blocked with a pending permit for (line, action): allowed, permit consumed, audit `reason_code` = permit code.
- Blocked without permit: 423, audit `reason_code` null.
- Allowed: 200, audit `reason_code` null.
