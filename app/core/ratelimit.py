"""Sign-in limits, counted in memory. Pure: no database, no web framework.

Three limits protect the account routes:

- sign-ups per client address, so one script cannot fill the demo's user cap
- sign-in attempts per client address, so one script cannot hammer the login route
- failed sign-ins per email, so a password cannot be found by trying many: after too many
  failures the email is locked for a while, whether or not an account exists for it, so the
  lockout does not reveal which emails are registered

The counts live in this process. That suits the demo, which runs as one process; several
processes or instances would each keep their own counts and would need a shared store such
as Redis. Memory is bounded: past MAX_KEYS keys the oldest key is dropped.
"""

import math
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass

MAX_KEYS = 10_000

REGISTER_PER_IP = (10, 3600.0)  # sign-ups per address per hour
LOGIN_PER_IP = (30, 300.0)  # sign-in attempts per address per 5 minutes
FAILURES_PER_EMAIL = (5, 900.0)  # failed sign-ins per email per 15 minutes


class SlidingWindow:
    """At most `limit` events per key in any `window` seconds. `limit=None` never blocks."""

    def __init__(
        self,
        limit: int | None,
        window: float,
        clock: Callable[[], float] = time.monotonic,
        max_keys: int = MAX_KEYS,
    ) -> None:
        if limit is not None and limit < 1:
            raise ValueError("limit must be at least 1, or None for no limit")
        if window <= 0:
            raise ValueError("window must be positive")
        if max_keys < 1:
            raise ValueError("max_keys must be at least 1")
        self.limit = limit
        self.window = window
        self.max_keys = max_keys
        self._clock = clock
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _live(self, key: str, now: float) -> deque[float] | None:
        events = self._events.get(key)
        if events is None:
            return None
        while events and events[0] <= now - self.window:
            events.popleft()
        if not events:
            del self._events[key]
            return None
        return events

    def _wait(self, key: str, now: float) -> int | None:
        events = self._live(key, now)
        if self.limit is None or events is None or len(events) < self.limit:
            return None
        # The next event is allowed once enough old ones have left the window.
        return max(1, math.ceil(events[-self.limit] + self.window - now))

    def _add(self, key: str, now: float) -> None:
        events = self._live(key, now)
        if events is None:
            while len(self._events) >= self.max_keys:
                self._events.pop(next(iter(self._events)))
            events = self._events[key] = deque()
        events.append(now)

    def retry_after(self, key: str) -> int | None:
        """Whole seconds until `key` may act again, or None if it may act now. Counts nothing."""
        if self.limit is None:
            return None
        with self._lock:
            return self._wait(key, self._clock())

    def record(self, key: str) -> None:
        """Count one event for `key`."""
        if self.limit is None:
            return
        with self._lock:
            self._add(key, self._clock())

    def hit(self, key: str) -> int | None:
        """Check and count in one step: None and counted if allowed, else seconds to wait."""
        if self.limit is None:
            return None
        with self._lock:
            now = self._clock()
            wait = self._wait(key, now)
            if wait is None:
                self._add(key, now)
            return wait

    def reset(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)

    def __len__(self) -> int:
        return len(self._events)


@dataclass(frozen=True)
class AuthLimits:
    register_per_ip: SlidingWindow
    login_per_ip: SlidingWindow
    failures_per_email: SlidingWindow

    @classmethod
    def default(cls, clock: Callable[[], float] = time.monotonic) -> "AuthLimits":
        return cls(
            SlidingWindow(*REGISTER_PER_IP, clock=clock),
            SlidingWindow(*LOGIN_PER_IP, clock=clock),
            SlidingWindow(*FAILURES_PER_EMAIL, clock=clock),
        )

    @classmethod
    def off(cls) -> "AuthLimits":
        return cls(SlidingWindow(None, 1), SlidingWindow(None, 1), SlidingWindow(None, 1))


def client_ip(headers: Mapping[str, str], peer: str | None, hops: int) -> str:
    """The address to count a request against.

    Behind `hops` trusted proxies, each proxy appends the address it received the request from
    to X-Forwarded-For, so the entry `hops` places from the right is the client as seen by the
    outermost trusted proxy. Entries further left were written by the client and could be
    anything, so they are never used. With hops=0, or without the header, the direct peer is
    used.
    """
    if hops > 0:
        parts = [p.strip() for p in headers.get("x-forwarded-for", "").split(",") if p.strip()]
        if len(parts) >= hops:
            return parts[-hops]
    return peer or "unknown"


AUTH = AuthLimits.default()
