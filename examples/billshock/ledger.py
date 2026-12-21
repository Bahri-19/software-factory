"""In-memory ledger: all business rules (cap check, 80% warning, cycle keying).

Concurrency: each line has its own lock. The check-and-append for an event runs
entirely under that lock, so concurrent events cannot push a cycle over its cap.
"""

import threading
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from billshock.money import DEFAULT_CAP, WARN_PCT
from billshock.notify import Notifier

WARN_TOKEN = "80%"
REJECT_REASON = "cycle total would exceed the roaming cap"


@dataclass
class Cycle:
    total: Decimal = Decimal("0.00")
    events: list[Decimal] = field(default_factory=list)
    warned: bool = False


@dataclass(frozen=True)
class Accepted:
    cycle_total: Decimal
    cap: Decimal
    warned: bool


@dataclass(frozen=True)
class Rejected:
    reason: str
    cap: Decimal
    cycle_total: Decimal
    amount: Decimal


class Ledger:
    def __init__(self, notifier: Notifier | None = None) -> None:
        self.notifier = notifier if notifier is not None else Notifier()
        self._registry_lock = threading.Lock()
        self._line_locks: dict[str, threading.Lock] = {}
        self.caps: dict[str, Decimal] = {}
        self.cycles: dict[tuple[str, date], Cycle] = {}

    def _lock_for(self, line_id: str) -> threading.Lock:
        with self._registry_lock:
            lock = self._line_locks.get(line_id)
            if lock is None:
                lock = threading.Lock()
                self._line_locks[line_id] = lock
            return lock

    def cap_for(self, line_id: str) -> Decimal:
        return self.caps.get(line_id, DEFAULT_CAP)

    def set_cap(self, line_id: str, cap: Decimal) -> None:
        with self._lock_for(line_id):
            self.caps[line_id] = cap

    def get_cycle(self, line_id: str, cycle_start: date) -> tuple[Decimal, Decimal]:
        """Return (cycle_total, cap). Read-only: does not create a cycle record."""
        with self._lock_for(line_id):
            cycle = self.cycles.get((line_id, cycle_start))
            total = cycle.total if cycle is not None else Decimal("0.00")
            return total, self.cap_for(line_id)

    def record_event(self, line_id: str, cycle_start: date, amount: Decimal) -> Accepted | Rejected:
        with self._lock_for(line_id):
            cap = self.cap_for(line_id)
            cycle = self.cycles.setdefault((line_id, cycle_start), Cycle())

            if cycle.total + amount > cap:
                return Rejected(REJECT_REASON, cap, cycle.total, amount)

            cycle.events.append(amount)
            cycle.total += amount

            threshold = (cap * WARN_PCT / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            warned_now = False
            if not cycle.warned and cycle.total >= threshold:
                cycle.warned = True
                warned_now = True
                self.notifier.record(line_id, cycle_start, WARN_TOKEN)

            return Accepted(cycle.total, cap, warned_now)

    def get_warnings(self, line_id: str, cycle_start: date) -> list[str]:
        return self.notifier.list_for(line_id, cycle_start)
