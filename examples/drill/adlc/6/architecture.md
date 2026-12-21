# Architecture: simswap_guard (ticket 6)

## Scope and imports

- New package `simswap_guard/` at the repository root. Nothing existing is imported or changed; no package
  exists yet under that name.
- Third-party: `fastapi` and `pydantic` only (pydantic ships with FastAPI, so it is not a new dependency).
  Tests use the visible `fastapi.testclient` and pytest.
- Standard library: `datetime`, `decimal`, `threading`, `collections`, `typing`.
- No network calls, no JavaScript, no persistence. State lives in process memory.

## Modules

| Module | Responsibility |
|---|---|
| `simswap_guard/__init__.py` | Empty package marker. |
| `simswap_guard/clock.py` | `WINDOW_SECONDS = 86400`, `WINDOW_US`; `parse_instant(text) -> datetime` (ISO-8601 with offset, aware); `elapsed_us(later, earlier) -> int`. |
| `simswap_guard/money.py` | `THRESHOLD_QAR = Decimal("500.00")`; `parse_amount(text) -> Decimal` (finite decimal string, else `ValueError`). |
| `simswap_guard/models.py` | Constants `ACTIONS`, `HIGH_RISK_ALWAYS`, `REASON_CODES`; pydantic request bodies `SwapIn`, `ActionIn`, `OverrideIn`. Validation failures become 422. |
| `simswap_guard/rules.py` | Pure functions, no state: `in_window(swap_at, at) -> bool`, `seconds_remaining(swap_at, at) -> int`, `is_blocked(action, amount, swap_at, at) -> bool`. |
| `simswap_guard/store.py` | In-memory state behind one `threading.Lock`: latest swap per line, pending overrides per (line, action), audit list per line. Methods: `record_swap`, `latest_swap`, `add_override`, `pop_override`, `append_audit`, `audit_records`. |
| `simswap_guard/app.py` | FastAPI `app` object and the four routes. Holds the single `Store` instance. Contains the decide flow shared by actions and overrides. |

`app.py` is the only module that knows about HTTP status codes. `rules.py` and `store.py` know nothing about FastAPI.

## Data model (in memory)

- `swaps: dict[str, datetime]`: line id -> latest swap instant (aware datetime). Only the maximum is kept.
- `overrides: dict[(str, str), deque[str]]`: (line id, action) -> FIFO of pending reason codes, one entry per
  accepted override. Oldest is consumed first.
- `audit: dict[str, list[dict]]`: line id -> append-only list of records
  `{"line_id", "action", "decision", "timestamp", "reason_code"}`. `timestamp` is the request's `at` string
  exactly as sent. No method edits or removes an entry; the list is only appended to, and reads return copies.

## Request flow

1. Pydantic validates the body (action in the 5 valid actions, `at` parses to an aware instant, `amount_qar` is a
   finite decimal string and is present for `money_transfer`, `reason_code` in the 3 codes). Any failure -> 422,
   nothing stored, nothing audited.
2. `app.py` takes the store lock for the whole decision so that decide-and-append is atomic and audit order equals
   request order.
3. `rules.is_blocked` is evaluated against the line's latest swap at the request's `at`.
4. Swaps: `POST /lines/{id}/swaps` stores `max(current, at)` and returns 200. Not audited.
5. Actions: if not blocked -> allowed, `reason_code` null. If blocked and a pending override exists for
   (line, action) -> pop the oldest, answer allowed with that code. If blocked and none -> 423 with
   `seconds_remaining`. Each outcome appends exactly one audit record.
6. Overrides: check `reason_code` (422 if not one of the 3). Check that `at` and `amount_qar` are valid (422). If
   the same request would not be blocked -> 409, nothing stored. Otherwise push the code onto the (line, action)
   queue, answer 200 `{"decision": "override", ...}`, and append one audit record with decision `override`.
7. `GET /lines/{id}/audit` returns `{"records": [...]}` for that line in append order; unknown line -> empty list
   (no entry created).

## Money

- Amounts arrive as strings and are parsed with `Decimal`. Never `float`.
- Blocking rule for `money_transfer`: blocked iff `amount > Decimal("500.00")`. So `500.00` passes, `500.01` blocks.
- Amounts are not rounded or re-quantised; the comparison is exact. `amount_qar` is ignored for other actions.

## Time

- Timestamps are parsed with `datetime.fromisoformat`, which in Python 3.11 accepts offsets and `Z`. A naive
  timestamp (no offset) is rejected with 422.
- All comparisons use aware datetimes, so they are instant-based regardless of offset.
- Elapsed time is computed in integer microseconds (`(at - swap_at) // timedelta(microseconds=1)`), never float.
- A line is inside its window iff `0 <= elapsed_us < WINDOW_US` (`WINDOW_US = 86_400_000_000`).
- `seconds_remaining = (WINDOW_US - elapsed_us) // 1_000_000` (floor), only computed when inside the window.
  At 86399 s this is 1; at 86400 s the line is no longer inside the window.
- A line with no swap is never inside a window.
- An action whose `at` is before the latest swap is not inside that window and is allowed, as the spec's
  `S <= at` rule says.

## Choices made here (for the builder)

- Pending overrides survive a newer swap and are consumed by the next blocked request of that action. The spec
  does not say otherwise.
- Overrides stack: N accepted overrides give N consumable credits for that (line, action).
- `amount_qar` on a non-`money_transfer` action is ignored, not rejected.
- Negative or zero amounts are valid decimals; zero and negative are never above 500.00, so they are allowed.
- Decimal strings are accepted at any scale (e.g. `500.001` is above the threshold and blocks).
