import heapq
import itertools
from dataclasses import dataclass, field


@dataclass
class Job:
    name: str
    payload: dict = field(default_factory=dict)
    priority: int = 5
    run_at: float = 0.0
    attempts: int = 0
    id: int = 0


class Queue:
    """Lower priority numbers run first. Equal priorities run in the order they were added."""

    def __init__(self, clock, lease_seconds=30):
        self.clock = clock
        self.lease_seconds = lease_seconds
        self._ids = itertools.count(1)
        self._order = itertools.count()
        self._heap = []
        self._leased = {}

    def put(self, job, delay=0):
        if not job.id:
            job.id = next(self._ids)
        job.run_at = self.clock.now() + delay
        heapq.heappush(self._heap, (job.priority, next(self._order), job))
        return job.id

    def claim(self):
        """Take the next job that is due, or return None."""
        self._reclaim_expired()
        waiting = []
        found = None
        while self._heap:
            entry = heapq.heappop(self._heap)
            if entry[2].run_at <= self.clock.now():
                found = entry[2]
                break
            waiting.append(entry)
        for entry in waiting:
            heapq.heappush(self._heap, entry)
        if found:
            found.attempts += 1
            self._leased[found.id] = (self.clock.now() + self.lease_seconds, found)
        return found

    def done(self, job):
        self._leased.pop(job.id, None)

    def _reclaim_expired(self):
        now = self.clock.now()
        for job_id, (expires, job) in list(self._leased.items()):
            if expires <= now:
                del self._leased[job_id]
                self.put(job)

    def __len__(self):
        return len(self._heap) + len(self._leased)
