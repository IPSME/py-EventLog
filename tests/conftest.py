
import pytest

from eventlog import EventLog, EventLog_mem


# The clock the log reads, under the test's control (the twin's jasmine.clock()). Unlike jasmine's,
# advancing it fires nothing: the log is polled, a timeout fires when process_timeouts() is called.
class Clock:
    def __init__(self):
        self.i_now_msec = 1000000       # Fixed base time: 1,000,000 ms

    def now(self):
        return self.i_now_msec

    def tick(self, i_msec):
        self.i_now_msec += i_msec


@pytest.fixture
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(EventLog_mem, 'now_msec_', clock.now)
    return clock


@pytest.fixture
def eventLog():
    return EventLog()


# a callback that remembers what it was called with (the twin's jasmine.createSpy())
class Spy:
    def __init__(self):
        self.list_calls = []

    def __call__(self, *args):
        self.list_calls.append(args)


@pytest.fixture
def spy():
    return Spy
