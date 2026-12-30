import pytest

from jobs import Queue, Worker, handlers
from jobs.clock import FakeClock


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def queue(clock):
    return Queue(clock)


@pytest.fixture
def worker(queue):
    handlers.sent.clear()
    return Worker(queue)
