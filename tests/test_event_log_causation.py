
# The pytest twin of npm-EventLog.git/tests/event-log-causation.spec.mjs.
#
# get_Events_since_idx / get_Events_by_causation_chain -- match the rest of the C++ IEventLog surface
# (cpp-EventLog.git/InMemory_EventLog.cpp: get_Events_since_idx / get_Events_by_causation_chain).

#-------------------------------------------------------------------------------------------------
# get_Events_since_idx

def test_since_idx_should_return_nothing_on_an_empty_log(eventLog):
    assert eventLog.get_Events_since_idx(0) == []


def test_since_idx_should_return_nothing_when_idx_is_out_of_range(eventLog):
    eventLog.add_Event('E0', 'id', {})
    assert eventLog.get_Events_since_idx(5) == []
    assert eventLog.get_Events_since_idx(-1) == []


def test_since_idx_should_return_all_events_from_newest_down_to_idx_newest_first(eventLog):
    idx0, evt0 = eventLog.add_Event('E0', 'id', {'n': 0})
    idx1, evt1 = eventLog.add_Event('E1', 'id', {'n': 1})
    idx2, evt2 = eventLog.add_Event('E2', 'id', {'n': 2})

    list_evts = eventLog.get_Events_since_idx(1)
    assert len(list_evts) == 2
    assert list_evts[0].evt is evt2   # newest first
    assert list_evts[1].evt is evt1
    assert [idx_evt.idx for idx_evt in list_evts] == [2, 1]
    # idx 0 excluded
    assert not any(idx_evt.evt is evt0 for idx_evt in list_evts)


def test_since_idx_should_include_the_whole_log_when_idx_is_0(eventLog):
    eventLog.add_Event('E0', 'id', {})
    eventLog.add_Event('E1', 'id', {})
    list_evts = eventLog.get_Events_since_idx(0)
    assert [idx_evt.idx for idx_evt in list_evts] == [1, 0]

#-------------------------------------------------------------------------------------------------
# get_Events_by_causation_chain

def test_should_set_metadata_idx_causation_when_add_Event_is_given_a_causation_idx(eventLog):
    idx_c, evt_cause = eventLog.add_Event('WARP', 'id', {})
    idx_e, evt_effect = eventLog.add_Event('ACK_WARP', 'id', {}, None, None, evt_cause.idx)

    assert 'idx_causation' not in evt_cause.metadata   # no cause -> not set
    assert evt_effect.metadata['idx_causation'] == evt_cause.idx


def test_chain_should_return_just_the_start_event_when_it_has_no_causation(eventLog):
    idx, evt = eventLog.add_Event('WARP', 'id', {})
    list_evts = eventLog.get_Events_by_causation_chain(evt.idx)
    assert len(list_evts) == 1
    assert list_evts[0].evt is evt


def test_chain_should_return_nothing_when_idx_start_is_out_of_range(eventLog):
    assert eventLog.get_Events_by_causation_chain(0) == []
    eventLog.add_Event('WARP', 'id', {})
    assert eventLog.get_Events_by_causation_chain(99) == []
    assert eventLog.get_Events_by_causation_chain(-1) == []


def test_chain_should_walk_the_full_chain_from_start_back_to_the_root_cause(eventLog):
    # WARP <- ACK_WARP <- ENGAGE <- ACK_ENGAGE  (each caused by the previous)
    idx_w, evt_warp = eventLog.add_Event('WARP', 'id', {})
    idx_aw, evt_ackWarp = eventLog.add_Event('ACK_WARP', 'id', {}, None, None, evt_warp.idx)
    idx_e, evt_engage = eventLog.add_Event('ENGAGE', 'id', {}, None, None, evt_ackWarp.idx)
    idx_ae, evt_ackEngage = eventLog.add_Event('ACK_ENGAGE', 'id', {}, None, None, evt_engage.idx)

    list_evts = eventLog.get_Events_by_causation_chain(evt_ackEngage.idx)
    assert [idx_evt.evt.type for idx_evt in list_evts] == ['ACK_ENGAGE', 'ENGAGE', 'ACK_WARP', 'WARP']
    assert [idx_evt.idx for idx_evt in list_evts] == [evt_ackEngage.idx, evt_engage.idx, evt_ackWarp.idx, evt_warp.idx]


def test_chain_should_stop_at_a_link_that_is_out_of_range(eventLog):
    idx_a, evt_a = eventLog.add_Event('A', 'id', {})
    idx_b, evt_b = eventLog.add_Event('B', 'id', {}, None, None, -1)

    assert [idx_evt.idx for idx_evt in eventLog.get_Events_by_causation_chain(evt_b.idx)] == [evt_b.idx]


def test_chain_should_stop_on_a_cycle_rather_than_loop_forever(eventLog):
    idx_a, evt_a = eventLog.add_Event('A', 'id', {})
    idx_b, evt_b = eventLog.add_Event('B', 'id', {}, None, None, evt_a.idx)
    # force a cycle: a now points back at b
    evt_a.metadata['idx_causation'] = evt_b.idx

    list_evts = eventLog.get_Events_by_causation_chain(evt_b.idx)
    # b -> a -> (b already seen, stop)
    assert [idx_evt.idx for idx_evt in list_evts] == [evt_b.idx, evt_a.idx]
