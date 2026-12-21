"""Instant parsing and window arithmetic. Pure functions, no clock."""

from datetime import datetime, timedelta

WINDOW_SECONDS = 86400
WINDOW_US = WINDOW_SECONDS * 1_000_000


def parse_instant(text: str) -> datetime:
    """Parse an ISO-8601 string that carries a UTC offset. Raise ValueError otherwise."""
    value = datetime.fromisoformat(text)
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must carry an offset")
    return value


def window_end(swap_at: datetime) -> datetime:
    """The instant at which a cooling-off window started at swap_at ends."""
    return swap_at + timedelta(seconds=WINDOW_SECONDS)


def elapsed_us(at: datetime, swap: datetime) -> int:
    """Whole microseconds from swap to at; negative when at is before swap."""
    return (at - swap) // timedelta(microseconds=1)


def in_window(elapsed: int | None) -> bool:
    """True for 0 <= elapsed < window. None (no swap) is outside."""
    return elapsed is not None and 0 <= elapsed < WINDOW_US


def seconds_remaining(elapsed: int) -> int:
    """Whole seconds left in the window, rounded down."""
    return (WINDOW_US - elapsed) // 1_000_000
