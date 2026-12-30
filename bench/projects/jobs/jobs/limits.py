from collections import deque


class RateLimit:
    """At most `count` events in any `window` seconds."""

    def __init__(self, clock, count, window):
        self.clock = clock
        self.count = count
        self.window = window
        self._events = deque()

    def allow(self):
        now = self.clock.now()
        while self._events and self._events[0] <= now - self.window:
            self._events.popleft()
        if len(self._events) >= self.count:
            return False
        self._events.append(now)
        return True
