"""Clock helpers: ISO-8601 instant parsing and exact elapsed-time arithmetic."""
from datetime import datetime, timedelta

WINDOW_SECONDS = 86400
WINDOW_US = WINDOW_SECONDS * 1_000_000


def parse_instant(text) -> datetime:
    """Parse an ISO-8601 timestamp with an offset (or 'Z') into an aware datetime.

    Raises ValueError for anything that is not a timezone-aware ISO-8601 instant.
    """
    if not isinstance(text, str):
        raise ValueError("timestamp must be a string")
    s = text.strip()
    if s[-1:] in ("Z", "z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError as exc:
        raise ValueError(f"invalid ISO-8601 timestamp: {text!r}") from exc
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"timestamp needs a UTC offset: {text!r}")
    return dt


def elapsed_us(later: datetime, earlier: datetime) -> int:
    """Integer microseconds from earlier to later (exact, no float rounding)."""
    return (later - earlier) // timedelta(microseconds=1)
