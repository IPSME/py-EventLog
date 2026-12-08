
import logging
import time
from collections import namedtuple

#-------------------------------------------------------------------------------------------------

logr_ = logging.getLogger('EventLog')

# Metadata key for the causation link: evt.metadata[kstr_METADATA_idx_causation] = idx of the Event
# that caused this one. Mirrors C++ kpsz_METADATA_idx_causation ("idx_causation").
kstr_METADATA_idx_causation = 'idx_causation'

# What the log hands out, and hands to a callback: an Event with its index (the twin's { idx, evt }).
t_idx_evt = namedtuple('t_idx_evt', ['idx', 'evt'])

# A queue entry (the twin's { idx, abs_deadline_ms, on_timeout }).
t_queued = namedtuple('t_queued', ['idx', 'abs_deadline_ms', 'on_timeout'])


# the LOCAL clock, in epoch ms (the twin's Date.now())
def now_msec_():
    return int(time.time() * 1000)

#-------------------------------------------------------------------------------------------------

class Event:
    __slots__ = ('type', 'dt', 'id', 'data', 'idx', 'metadata', 'abs_timeout_ms')

    def __init__(self, type, dt, id, data, idx):
        self.type = type
        self.dt = dt
        self.id = id
        self.data = data
        self.idx = idx              # an Event carries its own index (mirrors C++ ptr_evt->idx)
        self.metadata = {}          # Extensible key-value pairs (e.g. idx_causation); mirrors C++ IEvent::metadata
        self.abs_timeout_ms = None  # the instant its timeout is due, while one is armed

    def __repr__(self):
        return 'Event(idx=%r, type=%r, id=%r, dt=%r)' % (self.idx, self.type, self.id, self.dt)


class EventLog:
    def __init__(self):
        self.list_events = []       # In-memory event store
        self.dict_idx_id = {}       # id -> list of indices into list_events
        self.dict_timeouts = {}     # armed timeouts: idx -> timeout_callback

        # Dependency queue: an Event is queued (pushed) while it waits for its dependencies to
        # resolve, dequeued (popped/marked resolved) once they do, and purged afterwards.
        self.list_queue = []        # list of t_queued, newest at the front
        self.dict_queued = {}       # idx -> bool; False = pending (still queued), True = dequeued (resolved)

    def add_Event(self, type, id, data, timeout_ms=None, timeout_callback=None, idx_causation=None):
        idx = len(self.list_events)
        evt = Event(type, now_msec_(), id, data, idx)
        self.list_events.append(evt)

        if idx_causation is not None:
            evt.metadata[kstr_METADATA_idx_causation] = idx_causation   # link to the causing Event

        self.dict_idx_id.setdefault(id, []).append(idx)

        # Arm a timeout if specified; process_timeouts() fires it
        if timeout_ms and timeout_callback:
            evt.abs_timeout_ms = evt.dt + timeout_ms
            self.dict_timeouts[idx] = timeout_callback

        logr_.debug('Event added[%d] @%d: %s', idx, evt.dt, type)
        return t_idx_evt(idx, evt)

    def cancel_timeout(self, idx):
        if self.dict_timeouts.pop(idx, None) is None:
            return False
        self.list_events[idx].abs_timeout_ms = None
        return True

    def cancel_all_timeouts(self):
        for idx in self.dict_timeouts:
            self.list_events[idx].abs_timeout_ms = None
        self.dict_timeouts.clear()

    #---------------------------------------------------------------------------------------------
    # The log is POLLED: a timeout armed by add_Event fires here, in-band, on the thread that drives
    # the participant -- never on a timer or a thread of its own (the twin's setTimeout). Call it
    # once per pump tick, after the ME delivered what was pending: a reply that arrived in the same
    # tick then cancels the timeout it answers before this looks at it.
    #
    # Fires every timeout that is due (now >= its instant), in the order they were due. A callback
    # may cancel another due timeout (it then does not fire) or arm a new one (it waits for the
    # next call). A callback that raises is spent; the others stay armed and fire on the next call.
    #---------------------------------------------------------------------------------------------

    def process_timeouts(self):
        i_now_msec = now_msec_()
        list_due = sorted(
            (self.list_events[idx].abs_timeout_ms, idx)
            for idx in self.dict_timeouts
            if i_now_msec >= self.list_events[idx].abs_timeout_ms
        )

        for abs_timeout_ms, idx in list_due:
            timeout_callback = self.dict_timeouts.pop(idx, None)
            if timeout_callback is None:
                continue    # cancelled by a callback earlier in this sweep
            evt = self.list_events[idx]
            evt.abs_timeout_ms = None
            logr_.debug('Event timed-out[%d]: %s', idx, evt.type)
            timeout_callback(t_idx_evt(idx, evt))

    def get_Events_by_id(self, id, lookback_ms=None):
        list_result = []
        i_cutoff_msec = now_msec_() - lookback_ms if lookback_ms is not None else None

        for idx in reversed(self.dict_idx_id.get(id, [])):
            evt = self.list_events[idx]
            if i_cutoff_msec is not None and evt.dt < i_cutoff_msec:
                break
            list_result.append(t_idx_evt(idx, evt))

        return list_result  # Newest to oldest order

    def get_Events_by_predicate(self, lookback_ms, predicate):
        i_cutoff_msec = now_msec_() - lookback_ms
        list_result = []

        # Iterate backwards from the end
        for evt in reversed(self.list_events):
            if evt.dt < i_cutoff_msec:
                break   # Stop once we pass the cutoff
            if predicate(evt):
                list_result.append(t_idx_evt(evt.idx, evt))

        return list_result  # Newest to oldest order

    # All Events from the newest down to (and including) idx, newest first.
    # Mirrors C++ get_Events_since_idx; returns [] if idx is out of range.
    def get_Events_since_idx(self, idx):
        if idx < 0 or idx >= len(self.list_events):
            return []

        return [t_idx_evt(i, self.list_events[i]) for i in range(len(self.list_events) - 1, idx - 1, -1)]

    # Walk the causation chain starting at idx_start, following each Event's
    # metadata[idx_causation] link. Stops at the first Event with no causation,
    # an out-of-range link, or a cycle. Mirrors C++ get_Events_by_causation_chain.
    def get_Events_by_causation_chain(self, idx_start):
        list_result = []
        idx_current = idx_start

        while 0 <= idx_current < len(self.list_events):
            evt = self.list_events[idx_current]
            list_result.append(t_idx_evt(idx_current, evt))

            idx_causation = evt.metadata.get(kstr_METADATA_idx_causation)
            if idx_causation is None:
                break

            # Stop if we've already seen this idx (cycle detected).
            if any(idx_evt.idx == idx_causation for idx_evt in list_result):
                break

            idx_current = idx_causation

        return list_result  # From idx_start back along the chain

    #---------------------------------------------------------------------------------------------
    # Dependency queue: push/pop Events while waiting for their dependencies to resolve.
    #
    # - queue_Event(evt, abs_deadline_ms, on_timeout): push the Event onto the queue with an
    #   ABSOLUTE deadline in epoch ms. The deadline is NOT now()+duration; it is anchored to the
    #   message's own timestamp: abs_deadline_ms = JSON_Msg.dt_epoch_msec(msg) + ttl_max. This way
    #   an Event expires relative to when the message was SENT, not when it was locally received,
    #   so transit time is accounted for. A no-op if the Event is already queued.
    #   The optional on_timeout(t_idx_evt) action is invoked by purge_dequeued() if the Event
    #   reaches its deadline still pending -- the "deadline fired" hook (the broadcast-world
    #   equivalent of an RPC deadline: where a sender finalizes its 0..n-replies decision -- abort,
    #   give up, best-of-what-arrived).
    # - is_Event_queued(evt): True while the Event is queued AND not yet dequeued.
    # - dequeue_Event(evt): mark a queued Event as resolved (its dependencies arrived).
    # - purge_dequeued(): drop Events that have been dequeued OR whose deadline has passed,
    #   comparing the absolute deadline against the LOCAL clock. For events dropped on timeout
    #   (pending, past deadline) the on_timeout action is fired; resolved events are dropped
    #   silently. Actions fire AFTER the queue is settled so an action that re-queues or dequeues
    #   cannot corrupt the in-progress sweep.
    #
    # Note: evt.dt (set from the local clock in add_Event) is LOCAL time and drives the
    # get_Events_by_predicate / get_Events_by_id lookback windows; the queue deadline above is
    # message-anchored. Both are epoch ms, so they compare cleanly, but they come from different
    # clocks by design.
    #
    # Mirrors npm-EventLog.git/src/EventLog-mem.mjs and cpp-EventLog.git/InMemory_EventLog.cpp
    # (queue_Event/dequeue_Event/purge_dequeued).
    #---------------------------------------------------------------------------------------------

    def is_Event_queued(self, evt):
        # Queued AND still pending (not yet dequeued/resolved).
        return self.dict_queued.get(evt.idx) is False

    def queue_Event(self, evt, abs_deadline_ms, on_timeout=None):
        if self.is_Event_queued(evt):
            return  # Already queued, skip (first deadline + on_timeout kept)

        self.list_queue.insert(0, t_queued(evt.idx, abs_deadline_ms, on_timeout))  # push to front (newest first)
        self.dict_queued[evt.idx] = False
        logr_.debug('Event queued[%d] deadline@%d: %s', evt.idx, abs_deadline_ms, evt.type)

    def dequeue_Event(self, evt):
        if evt.idx in self.dict_queued:  # don't raise on unknown idx
            self.dict_queued[evt.idx] = True
            logr_.debug('Event dequeued[%d]: %s', evt.idx, evt.type)

    def purge_dequeued(self):
        i_now_msec = now_msec_()
        list_timed_out = []  # collect timeout actions; fire AFTER the queue settles
        list_kept = []
        for queued in self.list_queue:
            if self.dict_queued.get(queued.idx) is True:
                del self.dict_queued[queued.idx]
                logr_.debug('Event purged[%d] (resolved)', queued.idx)
            elif i_now_msec >= queued.abs_deadline_ms:
                del self.dict_queued[queued.idx]
                logr_.debug('Event purged[%d] (timed-out)', queued.idx)
                if queued.on_timeout:
                    list_timed_out.append(queued)
            else:
                list_kept.append(queued)
        self.list_queue = list_kept

        # Fire timeout actions only after the queue has settled, so an action that re-queues or
        # dequeues an Event cannot corrupt the sweep above.
        for queued in list_timed_out:
            logr_.debug('Event timed-out[%d]: firing on_timeout', queued.idx)
            queued.on_timeout(t_idx_evt(queued.idx, self.list_events[queued.idx]))

    def get_queue(self):
        return self.list_queue

    def clear(self):
        self.dict_timeouts.clear()  # Clear all timeouts before clearing events
        self.list_events.clear()
        self.dict_idx_id.clear()
        self.list_queue.clear()
        self.dict_queued.clear()
