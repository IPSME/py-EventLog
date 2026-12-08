
# The pytest twin of npm-EventLog.git/tests/event-log-queries.spec.mjs.
#
# Edge cases for the lookback queries get_Events_by_id / get_Events_by_predicate:
#   - empty / no-match results
#   - the lookback cutoff boundary (cutoff is INCLUSIVE: evt.dt == cutoff is kept)
#   - the early-break behaviour (iteration stops at the first event older than the cutoff)

#-------------------------------------------------------------------------------------------------
# get_Events_by_id edge cases

def test_by_id_should_return_nothing_for_an_id_that_was_never_seen(eventLog, clock):
    eventLog.add_Event('E', 'id1', {})
    assert eventLog.get_Events_by_id('nope') == []
    assert eventLog.get_Events_by_id('nope', 1000) == []


def test_by_id_should_return_nothing_on_an_empty_log(eventLog, clock):
    assert eventLog.get_Events_by_id('id1', 1000) == []


def test_by_id_should_return_all_matching_events_newest_first_when_lookback_ms_is_None(eventLog, clock):
    eventLog.add_Event('E0', 'id1', {'n': 0})        # t=1,000,000
    clock.tick(10000)
    eventLog.add_Event('E1', 'id1', {'n': 1})        # t=1,010,000
    eventLog.add_Event('OTHER', 'id2', {'n': 9})     # different id

    list_evts = eventLog.get_Events_by_id('id1')   # lookback None -> no cutoff
    assert len(list_evts) == 2
    assert list_evts[0].evt.data == {'n': 1}   # newest first
    assert list_evts[1].evt.data == {'n': 0}
    assert [idx_evt.idx for idx_evt in list_evts] == [1, 0]


def test_by_id_should_keep_an_event_exactly_on_the_cutoff(eventLog, clock):
    eventLog.add_Event('E0', 'id1', {'n': 0})   # t=1,000,000
    clock.tick(1000)
    eventLog.add_Event('E1', 'id1', {'n': 1})   # t=1,001,000 (now)

    # cutoff = now - 1000 = 1,000,000 == E0.dt -> E0 is NOT < cutoff -> kept
    list_evts = eventLog.get_Events_by_id('id1', 1000)
    assert [idx_evt.evt.data for idx_evt in list_evts] == [{'n': 1}, {'n': 0}]


def test_by_id_should_exclude_and_stop_at_an_event_just_past_the_cutoff(eventLog, clock):
    eventLog.add_Event('E0', 'id1', {'n': 0})   # t=1,000,000
    clock.tick(1000)
    eventLog.add_Event('E1', 'id1', {'n': 1})   # t=1,001,000 (now)

    # cutoff = now - 999 = 1,000,001 > E0.dt -> E0 < cutoff -> excluded
    list_evts = eventLog.get_Events_by_id('id1', 999)
    assert len(list_evts) == 1
    assert list_evts[0].evt.data == {'n': 1}

#-------------------------------------------------------------------------------------------------
# get_Events_by_predicate edge cases

def test_by_predicate_should_return_nothing_on_an_empty_log(eventLog, clock):
    assert eventLog.get_Events_by_predicate(1000, lambda evt: True) == []


def test_by_predicate_should_return_nothing_when_the_predicate_never_matches(eventLog, clock):
    eventLog.add_Event('E0', 'id1', {})
    eventLog.add_Event('E1', 'id1', {})
    assert eventLog.get_Events_by_predicate(10000, lambda evt: evt.type == 'NOPE') == []


def test_by_predicate_should_return_matches_newest_first(eventLog, clock):
    eventLog.add_Event('HIT', 'id1', {'n': 0})
    clock.tick(100)
    eventLog.add_Event('MISS', 'id1', {'n': 1})
    clock.tick(100)
    eventLog.add_Event('HIT', 'id1', {'n': 2})

    list_evts = eventLog.get_Events_by_predicate(10000, lambda evt: evt.type == 'HIT')
    assert len(list_evts) == 2
    assert list_evts[0].evt.data == {'n': 2}   # newest first
    assert list_evts[1].evt.data == {'n': 0}
    assert [idx_evt.idx for idx_evt in list_evts] == [2, 0]


def test_by_predicate_should_keep_an_event_exactly_on_the_cutoff(eventLog, clock):
    eventLog.add_Event('E0', 'id1', {'n': 0})   # t=1,000,000
    clock.tick(1000)
    eventLog.add_Event('E1', 'id1', {'n': 1})   # t=1,001,000 (now)

    # cutoff = now - 1000 = 1,000,000 == E0.dt -> kept
    list_evts = eventLog.get_Events_by_predicate(1000, lambda evt: True)
    assert len(list_evts) == 2


def test_by_predicate_should_stop_at_the_first_event_older_than_the_cutoff(eventLog, clock):
    eventLog.add_Event('HIT', 'id1', {'n': 0})   # t=1,000,000 (old, would match predicate)
    clock.tick(2000)
    eventLog.add_Event('HIT', 'id1', {'n': 1})   # t=1,002,000 (now)

    # cutoff = now - 1000 = 1,001,000 > E0.dt -> iteration breaks before E0
    list_evts = eventLog.get_Events_by_predicate(1000, lambda evt: evt.type == 'HIT')
    assert len(list_evts) == 1
    assert list_evts[0].evt.data == {'n': 1}
