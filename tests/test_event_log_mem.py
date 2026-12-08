
# The pytest twin of npm-EventLog.git/tests/event-log-mem.spec.mjs.
#
# The one deliberate difference from the twin is HOW a timeout fires: there it is a setTimeout,
# here the log is polled -- process_timeouts() fires what is due, on the caller's thread.

import pytest

#-------------------------------------------------------------------------------------------------
# constructor

def test_should_initialize_with_an_empty_events_list(eventLog):
    assert eventLog.list_events == []

#-------------------------------------------------------------------------------------------------
# add_Event

def test_add_1_event(eventLog, clock):
    idx, evt = eventLog.add_Event('TEST_EVENT', 'msg1', {'key': 'value'})
    assert isinstance(evt.dt, int)
    assert len(eventLog.list_events) == 1
    assert eventLog.list_events[0] is evt


def test_add_3_events(eventLog, clock):
    idx0, evt0 = eventLog.add_Event('EVENT1', 'msg1', {'data': 1})   # t=1,000,000
    clock.tick(1000)   # Advance 1 second
    idx1, evt1 = eventLog.add_Event('EVENT2', 'msg1', {'data': 2})   # t=1,001,000
    clock.tick(1000)   # Advance another second
    idx2, evt2 = eventLog.add_Event('EVENT3', 'msg2', {'data': 3})   # t=1,002,000

    assert len(eventLog.list_events) == 3
    assert eventLog.list_events[0] is evt0
    assert eventLog.list_events[1] is evt1
    assert eventLog.list_events[2] is evt2
    assert (idx0, idx1, idx2) == (0, 1, 2)


def test_should_return_the_added_event(eventLog, clock):
    idx_evt = eventLog.add_Event('TEST_EVENT', 'msg1', {})
    assert idx_evt.evt is eventLog.list_events[0]
    assert idx_evt.idx == 0
    assert idx_evt.evt.idx == 0        # an Event carries its own index


def test_an_event_is_stamped_with_the_local_clock_in_epoch_msec(eventLog, clock):
    idx, evt = eventLog.add_Event('TEST_EVENT', 'msg1', {})
    assert evt.dt == 1000000


def test_without_a_mocked_clock_dt_is_now_in_epoch_msec(eventLog):
    import time
    i_before_msec = int(time.time() * 1000)
    idx, evt = eventLog.add_Event('TEST_EVENT', 'msg1', {})
    assert i_before_msec <= evt.dt <= int(time.time() * 1000)

#-------------------------------------------------------------------------------------------------
# getRecentEvents

def test_should_return_events_matching_msg_id_predicate_within_lookback_ms(eventLog, clock):
    eventLog.add_Event('EVENT1', 'msg1', {'data': 1})   # t=1,000,000
    clock.tick(1000)
    eventLog.add_Event('EVENT2', 'msg1', {'data': 2})   # t=1,001,000
    clock.tick(1000)
    eventLog.add_Event('EVENT3', 'msg2', {'data': 3})   # t=1,002,000

    list_evts = eventLog.get_Events_by_predicate(1500, lambda evt: evt.id == 'msg1')
    assert len(list_evts) == 1                 # Only one event within 1500 ms
    assert list_evts[0].evt.dt == 1001000      # Newest (and only) match
    assert list_evts[0].evt.data == {'data': 2}

    list_evts = eventLog.get_Events_by_id('msg1', 1500)
    assert len(list_evts) == 1                 # Only one event within 1500 ms
    assert list_evts[0].evt.dt == 1001000      # Newest (and only) match
    assert list_evts[0].evt.data == {'data': 2}


def test_should_return_events_matching_msg_id_within_lookback_period(eventLog, clock):
    eventLog.add_Event('EVENT1', 'msg1', {'data': 1})   # t=1,000,000
    clock.tick(1000)   # Advance 1 second
    eventLog.add_Event('EVENT2', 'msg1', {'data': 2})   # t=1,001,000
    clock.tick(1000)   # Advance another second
    eventLog.add_Event('EVENT3', 'msg2', {'data': 3})   # t=1,002,000

    list_evts = eventLog.get_Events_by_predicate(1500, lambda evt: evt.type == 'EVENT3')   # Look back 1.5s from t=1,002,000
    assert len(list_evts) == 1
    assert list_evts[0].evt.type == 'EVENT3'

#-------------------------------------------------------------------------------------------------
# add_Event = timeouts

def test_should_add_event_without_timeout(eventLog, clock):
    idx, evt = eventLog.add_Event('test', 'id1', {'value': 1})
    assert len(eventLog.list_events) == 1
    assert evt.type == 'test'
    assert evt.id == 'id1'
    assert evt.data == {'value': 1}
    assert evt.abs_timeout_ms is None


def test_should_add_event_with_timeout(eventLog, clock, spy):
    timeout_callback = spy()
    idx, evt = eventLog.add_Event('test', 'id1', {'value': 1}, 5000, timeout_callback)

    assert len(eventLog.list_events) == 1
    assert evt.abs_timeout_ms == 1005000       # relative to now, kept as the instant it is due
    assert len(eventLog.dict_timeouts) == 1


def test_should_trigger_timeout_callback_after_specified_time(eventLog, clock, spy):
    timeout_callback = spy()
    idx, evt = eventLog.add_Event('test', 'id1', {'value': 1}, 5000, timeout_callback)

    clock.tick(5001)
    eventLog.process_timeouts()

    assert len(timeout_callback.list_calls) == 1
    (idx_evt,) = timeout_callback.list_calls[0]
    assert idx_evt.idx == idx
    assert idx_evt.evt is evt
    assert len(eventLog.dict_timeouts) == 0    # Timeout should be cleaned up
    assert evt.abs_timeout_ms is None


def test_a_timeout_is_due_at_its_instant_not_after_it(eventLog, clock, spy):
    timeout_callback = spy()
    eventLog.add_Event('test', 'id1', {'value': 1}, 5000, timeout_callback)

    clock.tick(4999)
    eventLog.process_timeouts()
    assert timeout_callback.list_calls == []

    clock.tick(1)   # 5000
    eventLog.process_timeouts()
    assert len(timeout_callback.list_calls) == 1


def test_nothing_fires_until_process_timeouts_is_called(eventLog, clock, spy):
    timeout_callback = spy()
    eventLog.add_Event('test', 'id1', {'value': 1}, 5000, timeout_callback)

    clock.tick(60000)
    assert timeout_callback.list_calls == []   # the log is polled: no timer, no thread

    eventLog.process_timeouts()
    assert len(timeout_callback.list_calls) == 1


def test_a_timeout_fires_once(eventLog, clock, spy):
    timeout_callback = spy()
    eventLog.add_Event('test', 'id1', {'value': 1}, 5000, timeout_callback)

    clock.tick(5001)
    eventLog.process_timeouts()
    eventLog.process_timeouts()

    assert len(timeout_callback.list_calls) == 1


def test_should_trigger_all_timeouts_after_specified_time(eventLog, clock, spy):
    cb1 = spy()
    cb2 = spy()
    eventLog.add_Event('test1', 'id1', {'value': 1}, 5000, cb1)
    eventLog.add_Event('test2', 'id2', {'value': 2}, 3000, cb2)

    clock.tick(2999)
    eventLog.process_timeouts()
    assert cb1.list_calls == []
    assert cb2.list_calls == []

    clock.tick(2)   # 3001
    eventLog.process_timeouts()
    assert cb1.list_calls == []
    assert len(cb2.list_calls) == 1
    assert len(eventLog.dict_timeouts) == 1

    clock.tick(1998)   # 4999
    eventLog.process_timeouts()
    assert len(cb2.list_calls) == 1

    clock.tick(2000)   # 6999
    eventLog.process_timeouts()
    assert len(cb1.list_calls) == 1
    assert len(cb2.list_calls) == 1
    assert len(eventLog.dict_timeouts) == 0


def test_timeouts_that_are_due_together_fire_in_the_order_they_were_due(eventLog, clock):
    list_fired = []
    eventLog.add_Event('late', 'id1', {}, 5000, lambda idx_evt: list_fired.append(idx_evt.evt.type))
    eventLog.add_Event('early', 'id2', {}, 3000, lambda idx_evt: list_fired.append(idx_evt.evt.type))
    eventLog.add_Event('early too', 'id3', {}, 3000, lambda idx_evt: list_fired.append(idx_evt.evt.type))

    clock.tick(10000)
    eventLog.process_timeouts()

    assert list_fired == ['early', 'early too', 'late']


def test_should_cancel_a_timeout(eventLog, clock, spy):
    cb1 = spy()
    cb2 = spy()
    idx1, evt1 = eventLog.add_Event('test1', 'id1', {'value': 1}, 5000, cb1)
    eventLog.add_Event('test2', 'id2', {'value': 2}, 5000, cb2)

    assert eventLog.cancel_timeout(idx1) is True
    assert evt1.abs_timeout_ms is None
    assert eventLog.cancel_timeout(idx1) is False      # nothing left to cancel
    assert eventLog.cancel_timeout(99) is False

    clock.tick(5001)
    eventLog.process_timeouts()

    assert cb1.list_calls == []
    assert len(cb2.list_calls) == 1


def test_should_cancel_all_timeouts(eventLog, clock, spy):
    cb1 = spy()
    cb2 = spy()
    idx1, evt1 = eventLog.add_Event('test1', 'id1', {'value': 1}, 5000, cb1)
    eventLog.add_Event('test2', 'id2', {'value': 2}, 5000, cb2)

    eventLog.cancel_all_timeouts()
    clock.tick(5001)
    eventLog.process_timeouts()

    assert cb1.list_calls == []
    assert cb2.list_calls == []
    assert len(eventLog.dict_timeouts) == 0
    assert evt1.abs_timeout_ms is None


def test_a_callback_that_cancels_another_due_timeout_keeps_it_from_firing(eventLog, clock, spy):
    cb_reply_expired = spy()
    idx_other, evt_other = eventLog.add_Event('other', 'id2', {}, 4000, cb_reply_expired)
    eventLog.add_Event('first', 'id1', {}, 3000, lambda idx_evt: eventLog.cancel_timeout(idx_other))

    clock.tick(10000)   # both are due
    eventLog.process_timeouts()

    assert cb_reply_expired.list_calls == []


def test_a_timeout_armed_by_a_callback_waits_for_the_next_process_timeouts(eventLog, clock, spy):
    cb_second = spy()
    eventLog.add_Event('first', 'id1', {}, 3000, lambda idx_evt: eventLog.add_Event('second', 'id2', {}, 1, cb_second))

    clock.tick(3000)
    eventLog.process_timeouts()
    assert cb_second.list_calls == []

    clock.tick(1)
    eventLog.process_timeouts()
    assert len(cb_second.list_calls) == 1


def test_a_callback_that_raises_does_not_lose_the_other_due_timeouts(eventLog, clock, spy):
    def cb_raises(idx_evt):
        raise RuntimeError('the app failed')
    cb_other = spy()
    eventLog.add_Event('raises', 'id1', {}, 3000, cb_raises)
    eventLog.add_Event('other', 'id2', {}, 4000, cb_other)

    clock.tick(10000)
    with pytest.raises(RuntimeError):
        eventLog.process_timeouts()             # an error in the app's callback is the app's to see

    eventLog.process_timeouts()                 # the one that raised is spent; the other is still due
    assert len(cb_other.list_calls) == 1


def test_no_timeout_without_both_a_duration_and_a_callback(eventLog, clock, spy):
    idx0, evt0 = eventLog.add_Event('test', 'id1', {}, 5000)
    idx1, evt1 = eventLog.add_Event('test', 'id1', {}, None, spy())
    idx2, evt2 = eventLog.add_Event('test', 'id1', {}, 0, spy())

    assert (evt0.abs_timeout_ms, evt1.abs_timeout_ms, evt2.abs_timeout_ms) == (None, None, None)
    assert len(eventLog.dict_timeouts) == 0

#-------------------------------------------------------------------------------------------------
# clear

def test_clear_should_remove_all_events_and_timeouts(eventLog, clock, spy):
    timeout_callback = spy()
    eventLog.add_Event('EVENT1', 'msg1', {'data': 1}, 5000, timeout_callback)
    eventLog.add_Event('EVENT2', 'msg1', {'data': 2})

    eventLog.clear()
    clock.tick(5001)
    eventLog.process_timeouts()

    assert eventLog.list_events == []
    assert eventLog.get_Events_by_id('msg1') == []
    assert timeout_callback.list_calls == []
