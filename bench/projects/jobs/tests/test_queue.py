from jobs import Job


def test_priority_then_order(queue):
    for name, priority in [("a", 5), ("b", 1), ("c", 5), ("d", 1)]:
        queue.put(Job(name, priority=priority))
    assert [queue.claim().name for _ in range(4)] == ["b", "d", "a", "c"]


def test_delayed_job_does_not_block_others(queue, clock):
    queue.put(Job("later", priority=1), delay=10)
    queue.put(Job("now"))
    assert queue.claim().name == "now"
    assert queue.claim() is None
    clock.advance(10)
    assert queue.claim().name == "later"


def test_lost_worker_gives_the_job_back(queue, clock):
    queue.put(Job("a"))
    first = queue.claim()
    clock.advance(29)
    assert queue.claim() is None
    clock.advance(1)
    second = queue.claim()
    assert second.id == first.id
    assert second.attempts == 2


def test_length_counts_running_jobs(queue):
    queue.put(Job("a"))
    queue.put(Job("b"))
    job = queue.claim()
    assert len(queue) == 2
    queue.done(job)
    assert len(queue) == 1
