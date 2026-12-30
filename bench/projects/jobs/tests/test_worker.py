from jobs import Job, Worker, handlers
from jobs.limits import RateLimit


def test_runs_everything(queue, worker):
    queue.put(Job("email.send", {"to": "a@example.com"}))
    report = queue.put(Job("report.build", {"rows": [1, 2, 3]}))
    assert worker.drain() == 2
    assert handlers.sent == ["a@example.com"]
    assert worker.results[report] == {"count": 3, "total": 6}
    assert len(queue) == 0


def test_failing_job_is_retried_then_buried(queue, worker, clock):
    queue.put(Job("report.build", {"rows": None}))
    times = []
    for _ in range(200):
        if worker.step():
            times.append(clock.now() - 1000)
        clock.advance(1)
    assert times == [0, 2, 8, 26]
    assert len(worker.dead) == 1
    assert "NoneType" in worker.dead[0][1]


def test_permanent_error_is_not_retried(queue, worker, clock):
    queue.put(Job("email.send", {"to": "nobody"}))
    worker.drain()
    clock.advance(100)
    assert worker.drain() == 0
    assert worker.dead[0][1] == "bad address nobody"


def test_unknown_job_names_the_job(queue, worker, clock):
    queue.put(Job("nope"))
    for _ in range(4):
        worker.drain()
        clock.advance(60)
    assert worker.dead[0][1] == "no handler for nope"


def test_rate_limit(queue, clock):
    worker = Worker(queue, limit=RateLimit(clock, 2, 10))
    for _ in range(3):
        queue.put(Job("report.build", {"rows": []}))
    assert worker.drain() == 2
    clock.advance(10)
    assert worker.drain() == 1


def test_payloads_are_not_shared(queue):
    first, second = Job("a"), Job("b")
    first.payload["x"] = 1
    assert second.payload == {}
