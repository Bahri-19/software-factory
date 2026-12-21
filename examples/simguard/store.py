"""In-memory state: latest swap per line, override permits, append-only audit. One lock guards all of it."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class AuditRecord:
    line_id: str
    action: str
    decision: str
    timestamp: str
    reason_code: str | None


class Store:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._swaps: dict[str, datetime] = {}
        self._permits: dict[tuple[str, str], list[str]] = {}
        self._audit: dict[str, list[AuditRecord]] = {}

    def record_swap(self, line_id: str, at: datetime) -> datetime:
        """Keep the greatest swap instant seen for the line and return it. An earlier swap never moves it."""
        with self._lock:
            existing = self._swaps.get(line_id)
            if existing is None or at > existing:
                self._swaps[line_id] = at
            return self._swaps[line_id]

    def latest_swap(self, line_id: str) -> datetime | None:
        with self._lock:
            return self._swaps.get(line_id)

    def add_permit(self, line_id: str, action: str, code: str) -> None:
        with self._lock:
            self._permits.setdefault((line_id, action), []).append(code)

    def take_permit(self, line_id: str, action: str) -> str | None:
        """Pop the oldest unused permit for (line, action), or return None if there is none."""
        with self._lock:
            queue = self._permits.get((line_id, action))
            if not queue:
                return None
            return queue.pop(0)

    def append_audit(self, record: AuditRecord) -> None:
        with self._lock:
            self._audit.setdefault(record.line_id, []).append(record)

    def records(self, line_id: str) -> list[AuditRecord]:
        """A copy of the line's audit records in append order; empty for an unknown line."""
        with self._lock:
            return list(self._audit.get(line_id, []))
