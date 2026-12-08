
# The pytest twin of npm-EventLog.git/tests/event-log-queue.spec.mjs.
#
# Queue (push/pop) functionality: an Event is queued while it waits for its dependencies to
# resolve, dequeued (marked resolved) once they do, and purged afterwards. Items that never
# resolve before their deadline are purged on timeout.

#-------------------------------------------------------------------------------------------------
# constructor

def test_should_initialize_with_an_empty_queue(eventLog, clock):
    assert eventLog.get_queue() == []

#-------------------------------------------------------------------------------------------------
# queue_Event / is_Event_queued

def test_should_report_a_freshly_added_event_as_NOT_queued(eventLog, clock):
    idx, evt = eventLog.add_Event('WARP', 'id1', {'value': 1})
    assert eventLog.is_Event_queued(evt) is False


def test_should_queue_an_event_and_report_it_as_queued(eventLog, clock):
    idx, evt = eventLog.add_Event('WARP', 'id1', {'value': 1})
    eventLog.queue_Event(evt, clock.now() + 5000)

    assert eventLog.is_Event_queued(evt) is True
    assert len(eventLog.get_queue()) == 1
    assert eventLog.get_queue()[0].idx == evt.idx


def test_should_not_queue_the_same_event_twice(eventLog, clock):
    idx, evt = eventLog.add_Event('WARP', 'id1', {'value': 1})
    eventLog.queue_Event(evt, clock.now() + 5000)
    eventLog.queue_Event(evt, clock.now() + 9999)   # duplicate, must be ignored

    assert len(eventLog.get_queue()) == 1
    assert eventLog.get_queue()[0].abs_deadline_ms == 1005000   # first deadline kept


def test_should_push_newest_events_to_the_front_of_the_queue(eventLog, clock):
    idx0, evt0 = eventLog.add_Event('WARP', 'id1', {'value': 1})
    idx1, evt1 = eventLog.add_Event('WARP', 'id2', {'value': 2})
    eventLog.queue_Event(evt0, clock.now() + 5000)
    eventLog.queue_Event(evt1, clock.now() + 5000)

    list_queue = eventLog.get_queue()
    assert len(list_queue) == 2
    assert list_queue[0].idx == evt1.idx   # newest first
    assert list_queue[1].idx == evt0.idx

#-------------------------------------------------------------------------------------------------
# dequeue_Event

def test_should_mark_a_queued_event_as_resolved(eventLog, clock):
    idx, evt = eventLog.add_Event('WARP', 'id1', {'value': 1})
    eventLog.queue_Event(evt, clock.now() + 5000)
    assert eventLog.is_Event_queued(evt) is True

    eventLog.dequeue_Event(evt)
    assert eventLog.is_Event_queued(evt) is False
    # still present in the queue until purged
    assert len(eventLog.get_queue()) == 1


def test_should_not_raise_when_dequeuing_an_event_that_was_never_queued(eventLog, clock):
    idx, evt = eventLog.add_Event('WARP', 'id1', {'value': 1})
    eventLog.dequeue_Event(evt)

#-------------------------------------------------------------------------------------------------
# purge_dequeued

def test_should_remove_events_that_have_been_dequeued(eventLog, clock):
    idx, evt = eventLog.add_Event('WARP', 'id1', {'value': 1})
    eventLog.queue_Event(evt, clock.now() + 5000)
    eventLog.dequeue_Event(evt)

    eventLog.purge_dequeued()

    assert len(eventLog.get_queue()) == 0
    assert eventLog.is_Event_queued(evt) is False


def test_should_keep_events_that_are_still_pending_and_not_expired(eventLog, clock):
    idx, evt = eventLog.add_Event('WARP', 'id1', {'value': 1})
    eventLog.queue_Event(evt, clock.now() + 5000)

    clock.tick(1000)   # t=1,001,000 < deadline 1,005,000
    eventLog.purge_dequeued()

    assert len(eventLog.get_queue()) == 1
    assert eventLog.is_Event_queued(evt) is True


def test_should_remove_events_whose_deadline_has_passed(eventLog, clock):
    idx, evt = eventLog.add_Event('WARP', 'id1', {'value': 1})
    eventLog.queue_Event(evt, clock.now() + 5000)   # deadline 1,005,000

    clock.tick(5001)   # t=1,005,001 >= deadline
    eventLog.purge_dequeued()

    assert len(eventLog.get_queue()) == 0
    assert eventLog.is_Event_queued(evt) is False


def test_the_deadline_instant_itself_is_expired(eventLog, clock):
    idx, evt = eventLog.add_Event('WARP', 'id1', {'value': 1})
    eventLog.queue_Event(evt, clock.now() + 5000)

    clock.tick(5000)
    eventLog.purge_dequeued()

    assert len(eventLog.get_queue()) == 0


def test_should_fire_on_timeout_for_an_event_dropped_on_timeout(eventLog, clock):
    idx, evt = eventLog.add_Event('WARP', 'id1', {'value': 1})
    list_fired = []
    eventLog.queue_Event(evt, clock.now() + 5000, lambda idx_evt: list_fired.append(idx_evt))

    clock.tick(5001)   # past deadline
    eventLog.purge_dequeued()

    assert len(list_fired) == 1
    assert list_fired[0].idx == evt.idx
    assert list_fired[0].evt is evt   # the live event, not a snapshot
    assert len(eventLog.get_queue()) == 0


def test_should_NOT_fire_on_timeout_for_an_event_that_resolved_before_its_deadline(eventLog, clock):
    idx, evt = eventLog.add_Event('WARP', 'id1', {'value': 1})
    list_fired = []
    eventLog.queue_Event(evt, clock.now() + 5000, lambda idx_evt: list_fired.append(idx_evt))

    eventLog.dequeue_Event(evt)   # resolved
    clock.tick(5001)              # even past the deadline now
    eventLog.purge_dequeued()

    assert list_fired == []
    assert len(eventLog.get_queue()) == 0


def test_should_tolerate_an_on_timeout_action_that_re_queues_another_event(eventLog, clock):
    idx0, evt0 = eventLog.add_Event('WARP', 'id1', {'value': 1})
    idx1, evt1 = eventLog.add_Event('WARP', 'id2', {'value': 2})
    # When evt0 times out, its action parks evt1 with a fresh deadline.
    eventLog.queue_Event(evt0, clock.now() + 5000, lambda idx_evt: eventLog.queue_Event(evt1, clock.now() + 5000))

    clock.tick(5001)
    eventLog.purge_dequeued()   # evt0 fires -> queues evt1; must not corrupt the sweep

    list_queue = eventLog.get_queue()
    assert len(list_queue) == 1
    assert list_queue[0].idx == evt1.idx
    assert eventLog.is_Event_queued(evt1) is True


def test_should_purge_resolved_and_expired_but_keep_pending_ones_in_one_pass(eventLog, clock):
    idx_r, evt_resolved = eventLog.add_Event('WARP', 'id1', {'value': 1})
    idx_e, evt_expired = eventLog.add_Event('WARP', 'id2', {'value': 2})
    idx_p, evt_pending = eventLog.add_Event('WARP', 'id3', {'value': 3})

    eventLog.queue_Event(evt_resolved, clock.now() + 10000)
    eventLog.queue_Event(evt_expired, clock.now() + 2000)    # deadline 1,002,000
    eventLog.queue_Event(evt_pending, clock.now() + 10000)   # deadline 1,010,000

    eventLog.dequeue_Event(evt_resolved)

    clock.tick(3000)   # t=1,003,000: evt_expired past deadline
    eventLog.purge_dequeued()

    list_queue = eventLog.get_queue()
    assert len(list_queue) == 1
    assert list_queue[0].idx == evt_pending.idx
    assert eventLog.is_Event_queued(evt_pending) is True


def test_a_purged_event_can_be_queued_again(eventLog, clock):
    idx, evt = eventLog.add_Event('WARP', 'id1', {'value': 1})
    eventLog.queue_Event(evt, clock.now() + 5000)
    eventLog.dequeue_Event(evt)
    eventLog.purge_dequeued()

    eventLog.queue_Event(evt, clock.now() + 7000)

    assert eventLog.is_Event_queued(evt) is True
    assert eventLog.get_queue()[0].abs_deadline_ms == 1007000

#-------------------------------------------------------------------------------------------------
# integration: waiting for two dependencies to resolve

def test_should_hold_a_tx_event_until_both_dependencies_are_dequeued_then_purge(eventLog, clock):
    # A transaction event waits on a population + rainfall dependency.
    idx, evt_tx = eventLog.add_Event('TX_REQUEST', 'tx1', {'need': ['pop', 'rain']})
    eventLog.queue_Event(evt_tx, clock.now() + 30000)

    # First dependency resolves -> still waiting (we model the tx as resolved only
    # once the caller dequeues it after all deps arrive).
    eventLog.purge_dequeued()
    assert eventLog.is_Event_queued(evt_tx) is True
    assert len(eventLog.get_queue()) == 1

    # Both dependencies arrived -> caller dequeues the tx event.
    eventLog.dequeue_Event(evt_tx)
    eventLog.purge_dequeued()

    assert eventLog.is_Event_queued(evt_tx) is False
    assert len(eventLog.get_queue()) == 0

#-------------------------------------------------------------------------------------------------
# clear

def test_clear_should_empty_the_queue_and_its_bookkeeping(eventLog, clock):
    idx, evt = eventLog.add_Event('WARP', 'id1', {'value': 1})
    eventLog.queue_Event(evt, clock.now() + 5000)
    assert len(eventLog.get_queue()) == 1

    eventLog.clear()

    assert len(eventLog.get_queue()) == 0
    assert eventLog.is_Event_queued(evt) is False
