from . import handlers  # noqa: F401  (registers the handlers)
from .registry import find
from .retry import RetryPolicy


class Worker:
    def __init__(self, queue, policy=None, limit=None):
        self.queue = queue
        self.policy = policy or RetryPolicy()
        self.limit = limit
        self.results = {}
        self.dead = []

    def step(self):
        """Run one job. Returns False when there was nothing to do."""
        if self.limit and not self.limit.allow():
            return False
        job = self.queue.claim()
        if job is None:
            return False
        try:
            self.results[job.id] = find(job.name)(job.payload)
        except Exception as error:
            self.queue.done(job)
            if self.policy.should_retry(job.attempts, error):
                self.queue.put(job, delay=self.policy.delay(job.attempts))
            else:
                self.dead.append((job, str(error)))
        else:
            self.queue.done(job)
        return True

    def drain(self):
        count = 0
        while self.step():
            count += 1
        return count
