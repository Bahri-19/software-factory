# Architecture: Bill-shock guard (roaming cap ticket 1)

Source: adlc/1/intent.md and adlc/1/specs.md. API contract is copied from specs.md, not changed.

## Module layout

- `billshock/app.py`: FastAPI object `app`. Five routes (events POST, cycle GET, cap PUT, warnings GET). Maps request strings to Decimal, calls the ledger, returns the contract JSON. Returns the 409 body via `JSONResponse(status_code=409, ...)`. Pydantic validation errors give 422.
- `billshock/ledger.py`: in-memory state and all business rules (cap check, 80% warning, cycle keying). Holds one `threading.Lock` per line. Exposes `record_event`, `get_cycle`, `set_cap`, `get_warnings`.
- `billshock/money.py`: `DEFAULT_CAP = Decimal("300.00")`, `parse_amount(str) -> Decimal` (rounds half-up to 2dp, raises on non-numeric), `fmt(Decimal) -> str` (always 2dp), `WARN_PCT = 80`, `BLOCK_PCT = 100`.
- `billshock/notify.py`: `Notifier` stub. `record(line_id, cycle_start, token)` appends to a list. `list_for(line_id, cycle_start) -> list[str]`. Sends nothing.

Dependencies: app -> ledger -> money, ledger -> notify. No module imports app.

## Data shape

- Line (key `line_id`, opaque string): `cap: Decimal`, default `DEFAULT_CAP`. Stored in `ledger.caps: dict`. Not tied to any cycle.
- Cycle (key `(line_id, cycle_start)`, `cycle_start` a `date`): `total: Decimal` (2dp), `events: list[Decimal]` (append-only, accepted events only), `warned: bool` (default False).
- Warnings are stored in `Notifier`, not in the cycle record. The "already warned" check uses `Cycle.warned`, which is set inside the lock.

## Rounding

- Every amount (event and cap) is parsed with `Decimal(str)` and quantized to `0.01` with `ROUND_HALF_UP` on input. "0.125" -> "0.13", "0.124" -> "0.12", "10" -> "10.00", "250.5" -> "250.50".
- Totals are sums of already-2dp values, so they stay exact. No float is used anywhere.
- Comparisons use Decimal only.

## Event flow (POST /lines/{id}/events)

1. Parse and round `amount_qar` and `cycle_start`. Reject amount <= 0 with 422 (see open questions).
2. Acquire the line lock.
3. Get or create the cycle record. Read `cap = caps.get(line, DEFAULT_CAP)`.
4. If `total + amount > cap`: return 409 `{reason, cap_qar, cycle_total_qar, event_amount_qar}`. Nothing is changed.
5. Otherwise append the amount, set `total += amount`.
6. If `not warned` and `total >= cap * 80 / 100` (quantized): set `warned = True`, call `notifier.record(line, cycle, "80%")`, and set the response flag `warned = True`.
7. Release the lock. Return 200 `{cycle_total_qar, cap_qar, warned}`.

The lock makes check-and-append atomic, so concurrent events cannot push a total above the cap.

## Cycle reset

No reset job exists. A cycle is identified by its `cycle_start` key, so a new cycle starts with a fresh record (total 0.00, warned False). Old records are not touched. The cap is per line and is not keyed by cycle, so it carries over.

## Open questions

1. **Decision log (intent, Users).** The intent says the billing team reads a decision log, but no store or endpoint is specified. Default: the 409 body is the only record of a rejection, and rejections are not stored. Owner: requester.
2. **Amount <= 0 and cap <= 0 (not in specs).** Default: 422 for both. Zero-amount events are rejected, not accepted as no-ops. Owner: requester.
3. **`warned` flag (specs Q1).** Default as in specs: true only on the response that records the warning.
4. **Cap change mid-cycle (specs Q3).** Default: no re-evaluation. The new cap applies to later events only. A total at or above 80% of a newly raised cap does not trigger a warning retroactively.
5. **Input precision (specs Q4).** Default: round on input, half-up.
6. **Time zone (intent A4).** The service does not compute cycle boundaries; the caller sends `cycle_start`. Confirm that Asia/Qatar boundaries are the caller's job.
7. **Persistence.** State is in memory and is lost on restart. Acceptable because production deployment is out of scope; flag before any real use.
