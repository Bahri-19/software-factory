"""In-memory, per-process state for the SIM-swap guard.

- latest swap instant per line (a later instant replaces an earlier one, never the reverse)
- single-use override credits per (line, action), oldest consumed first
- append-only audit records per line, returned as copies
No decision logic here.
"""
from datetime import datetime
from threading import Lock
from typing import Dict, List, Optional, Tuple


class Store:
    def __init__(self):
        self._latest: Dict[str, datetime] = {}
        self._overrides: Dict[Tuple[str, str], List[str]] = {}
        self._audit: Dict[str, List[dict]] = {}
        self._lock = Lock()

    def append_audit(self, line_id: str, record: dict) -> None:
        with self._lock:
            self._audit.setdefault(line_id, []).append(dict(record))

    def audit_records(self, line_id: str) -> List[dict]:
        with self._lock:
            return [dict(r) for r in self._audit.get(line_id, [])]

    def record_swap(self, line_id: str, at: datetime) -> None:
        with self._lock:
            current = self._latest.get(line_id)
            if current is None or at > current:
                self._latest[line_id] = at

    def latest_swap(self, line_id: str) -> Optional[datetime]:
        with self._lock:
            return self._latest.get(line_id)

    def add_override(self, line_id: str, action: str, code: str) -> None:
        with self._lock:
            self._overrides.setdefault((line_id, action), []).append(code)

    def pop_override(self, line_id: str, action: str) -> Optional[str]:
        with self._lock:
            credits = self._overrides.get((line_id, action))
            if not credits:
                return None
            return credits.pop(0)
