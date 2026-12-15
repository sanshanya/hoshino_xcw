"""Process-local admission control for XCW turns on stateful dsh workers."""

from collections import OrderedDict
from contextlib import contextmanager
from threading import Lock
from typing import NamedTuple


class Session(NamedTuple):
    bot: str
    kind: str
    peer: str


class Busy(Exception):
    """The caller may queue the turn or retry later."""


class WorkerPool:
    """Reserve one slot per active turn. No network calls or credential storage."""

    def __init__(self, workers, slots=1, max_sessions=1024):
        names = tuple(workers)
        if (isinstance(workers, str) or not names
                or any(not isinstance(n, str) or not n.strip() for n in names)
                or len(set(names)) != len(names)):
            raise ValueError("expected distinct worker aliases")
        if any(type(n) is not int or n < 1 for n in (slots, max_sessions)):
            raise ValueError("limits must be positive integers")
        self._load = OrderedDict.fromkeys(names, 0)
        self._slots = slots
        self._limit = max_sessions
        self._bindings = {}
        self._active = set()
        self._paused = set()
        self._lock = Lock()

    def set_available(self, worker, available):
        """Pause admissions without interrupting turns or migrating history."""
        with self._lock:
            if worker not in self._load:
                raise ValueError("unknown worker")
            if available:
                self._paused.discard(worker)
            else:
                self._paused.add(worker)

    def close_session(self, session):
        """Release affinity only after the caller has ended the session."""
        with self._lock:
            if session in self._active:
                raise Busy("turn in progress")
            self._bindings.pop(session, None)

    @contextmanager
    def turn(self, session):
        if (not isinstance(session, Session) or session.kind not in ("group", "private")
                or any(not isinstance(v, str) or not v.strip() for v in session)):
            raise ValueError("invalid session scope")
        with self._lock:
            if session in self._active:
                raise Busy("turn in progress")
            worker = self._bindings.get(session)
            if worker is None:
                if len(self._bindings) >= self._limit:
                    raise Busy("session limit reached")
                candidates = (w for w in self._load if w not in self._paused)
                worker = min(candidates, key=self._load.get, default=None)
            if worker is None or worker in self._paused or self._load[worker] >= self._slots:
                raise Busy("no available slot")
            self._bindings[session] = worker
            self._active.add(session)
            self._load[worker] += 1
            # Rotate equal-load ties in insertion order.
            self._load.move_to_end(worker)
        try:
            yield worker
        finally:
            with self._lock:
                self._active.remove(session)
                self._load[worker] -= 1
