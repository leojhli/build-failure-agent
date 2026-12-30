import time


class SystemClock:
    def now(self):
        return time.time()


class FakeClock:
    """A clock for tests. Time moves only when told to."""

    def __init__(self, start=1000.0):
        self._now = start

    def now(self):
        return self._now

    def advance(self, seconds):
        self._now += seconds
