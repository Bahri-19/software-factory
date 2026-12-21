"""Warning notifier stub. Records warnings in memory; sends nothing."""

import threading
from datetime import date


class Notifier:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._records: dict[tuple[str, date], list[str]] = {}

    def record(self, line_id: str, cycle_start: date, token: str) -> None:
        with self._lock:
            self._records.setdefault((line_id, cycle_start), []).append(token)

    def list_for(self, line_id: str, cycle_start: date) -> list[str]:
        with self._lock:
            return list(self._records.get((line_id, cycle_start), []))
