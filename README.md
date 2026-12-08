# py-EventLog  (`rootintf-eventlog`)

The in-memory event log of an IPSME participant, for Python: an id-indexed store, timeouts, the
dependency queue (push/pop while waiting for dependencies), and causation chains. The twin of
`npm-EventLog` (`@rootintf/eventlog`) and `cpp-EventLog`.

```python
from eventlog import EventLog

eventLog = EventLog()

idx, evt = eventLog.add_Event('1Store:query', json_msg["id"], json_msg)      # -> (idx, evt), also .idx / .evt
eventLog.queue_Event(evt, JSON_Msg.dt_epoch_msec(json_msg) + QUERY_TTL_MSEC)  # park it: a message-anchored deadline

for idx, evt in eventLog.get_Events_by_id(json_eff["_cause"]["id"], LOOKBACK_MSEC):   # correlate an answer, newest first
    if eventLog.is_Event_queued(evt):
        eventLog.dequeue_Event(evt)
```

| method | |
|---|---|
| `add_Event(type, id, data, timeout_ms=None, timeout_callback=None, idx_causation=None)` | append; returns `(idx, evt)`. `evt` has `type`, `dt` (local clock, epoch ms), `id`, `data`, `idx`, `metadata`, `abs_timeout_ms`. |
| `cancel_timeout(idx)` / `cancel_all_timeouts()` | |
| `process_timeouts()` | fire the timeouts that are due (see below) |
| `get_Events_by_id(id, lookback_ms=None)` | newest first; the cutoff is inclusive |
| `get_Events_by_predicate(lookback_ms, predicate)` | newest first; stops at the first event older than the cutoff |
| `get_Events_since_idx(idx)` | newest first, down to and including `idx` |
| `get_Events_by_causation_chain(idx_start)` | from `idx_start` back along `metadata['idx_causation']` |
| `queue_Event(evt, abs_deadline_ms, on_timeout=None)` | park; a no-op for an event that is already pending |
| `is_Event_queued(evt)` / `dequeue_Event(evt)` | pending? / resolve |
| `purge_dequeued()` | drop resolved parks and parks past their deadline, firing `on_timeout` for the latter |
| `get_queue()` | `[(idx, abs_deadline_ms, on_timeout)]`, newest first |
| `clear()` | |

A callback (`timeout_callback`, `on_timeout`) is called with one argument, the `(idx, evt)` pair.

## Polled: the one difference from the twins

In the npm twin a timeout armed by `add_Event` is a `setTimeout`; in the C++ twin it is a detached
thread. Here nothing fires by itself: **`process_timeouts()` fires what is due, on the thread that
calls it**, so a callback runs on the same thread as the participant's handlers and never races the
log. The bridge calls it once per tick of the drive loop:

```
process_msgs():
    IPSME_MsgEnv.process_msgs()      # deliver what is pending: this is what can cancel a timeout
    eventLog.process_timeouts()      # then fire the timeouts nothing cancelled
    for each responder: reprocess()  # advance / resolve / expire its own parks
    eventLog.purge_dequeued()        # once, after every responder had its pass
```

A timeout is therefore up to one tick late, never early. It is due at its instant
(`now >= evt.dt + timeout_ms`); timeouts due together fire in the order they were due; a callback
may cancel another due timeout or arm a new one (which waits for the next call). A callback that
raises is spent and the exception reaches the caller; the others stay armed.

The log itself is not thread-safe: drive it from the one thread that pumps.

## Develop

Python >= 3.9 (tested on 3.10 and 3.14). No dependencies.

```sh
python -m pip install -e ".[test]"
python -m pytest
```

The tests are the pytest twins of `npm-EventLog`'s four specs, with the clock under the test's
control (`tests/conftest.py`).
