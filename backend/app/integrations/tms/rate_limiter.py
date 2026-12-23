"""One rolling request window per opaque credential digest in this process."""

from collections import deque
from threading import Lock
from time import monotonic, sleep

from .exceptions import RateLimitError


class RateLimiter:
    def __init__(self, clock=monotonic, wait=sleep):
        self.clock = clock
        self.wait = wait
        self._lock = Lock()
        self._requests: dict[bytes, deque[float]] = {}
        self._blocked_until: dict[bytes, float] = {}

    def defer(self, key: bytes, seconds: float) -> None:
        # Share a server's 429 cooldown with other clients using this credential.
        with self._lock:
            self._blocked_until[key] = max(
                self._blocked_until.get(key, 0), self.clock() + seconds
            )

    def acquire(self, key: bytes, deadline: float, *, background=False) -> None:
        while True:
            with self._lock:
                now = self.clock()
                cutoff = now - 60
                for token, starts in list(self._requests.items()):
                    if not starts or starts[-1] <= cutoff:
                        del self._requests[token]
                for token, until in list(self._blocked_until.items()):
                    if until <= now:
                        del self._blocked_until[token]

                starts = self._requests.setdefault(key, deque())
                while starts and starts[0] <= cutoff:
                    starts.popleft()
                allowed_at = self._blocked_until.get(key, now)
                if background and len(starts) >= 20:
                    raise RateLimitError()
                if len(starts) >= 30:
                    allowed_at = max(allowed_at, starts[0] + 60)
                if allowed_at >= deadline:
                    raise RateLimitError()
                if allowed_at <= now:
                    starts.append(now)
                    return

            # Release the lock so another key can proceed. Recheck after wakeup.
            self.wait(allowed_at - now)


shared_limiter = RateLimiter()
