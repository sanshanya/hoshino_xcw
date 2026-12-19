"""Process-local admission control for XCW turns on stateful dsh workers."""

import hmac
import json
import os
from collections import OrderedDict
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from typing import NamedTuple


class Session(NamedTuple):
    bot: str
    kind: str
    peer: str


class Busy(Exception):
    """The caller may queue the turn or retry later."""


class BindingFile:
    """Single-owner snapshot. Keep the key separate from the local state file."""

    def __init__(self, path, key):
        if not isinstance(key, bytes) or len(key) < 32:
            raise ValueError("provide at least 32 random bytes")
        self.path = Path(path).resolve()
        self._key = key

    def scope(self, session):
        data = json.dumps(list(session)).encode()
        return hmac.digest(self._key, b"scope:" + data, "sha256").hex()

    def _tag(self, bindings):
        data = json.dumps(bindings, sort_keys=True).encode()
        return hmac.digest(self._key, b"bindings-v1:" + data, "sha256").hex()

    def load(self):
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {}
        snapshot = json.loads(raw)
        bindings = snapshot["bindings"]
        if not hmac.compare_digest(self._tag(bindings), snapshot["tag"]):
            raise ValueError("binding file or key mismatch")
        return bindings

    def save(self, bindings):
        snapshot = {"bindings": bindings, "tag": self._tag(bindings)}
        tmp = NamedTemporaryFile(mode="w", encoding="utf-8", delete=False,
                                 dir=self.path.parent, prefix=".xcw-bindings-")
        try:
            with tmp:
                json.dump(snapshot, tmp)
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(tmp.name, self.path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


class WorkerPool:
    """Reserve one slot per active turn. No network calls or credential storage."""

    def __init__(self, workers, slots=1, max_sessions=1024, *, store=None):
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
        self._store = store
        self._bindings = {} if store is None else store.load()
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

    def _scope(self, session):
        if (not isinstance(session, Session) or session.kind not in ("group", "private")
                or any(not isinstance(v, str) or not v.strip() for v in session)):
            raise ValueError("invalid session scope")
        return session if self._store is None else self._store.scope(session)

    def _bind(self, scope, worker):
        updated = self._bindings if self._store is None else self._bindings.copy()
        if worker is None:
            del updated[scope]
        else:
            updated[scope] = worker
        if self._store is not None:
            self._store.save(updated)
        self._bindings = updated

    def close_session(self, session):
        """Release affinity only after the caller has ended the session."""
        session = self._scope(session)
        with self._lock:
            if session in self._active:
                raise Busy("turn in progress")
            if session in self._bindings:
                self._bind(session, None)

    @contextmanager
    def turn(self, session):
        session = self._scope(session)
        with self._lock:
            if session in self._active:
                raise Busy("turn in progress")
            worker = self._bindings.get(session)
            if worker is None:
                if len(self._bindings) >= self._limit:
                    raise Busy("session limit reached")
                candidates = (w for w in self._load if w not in self._paused)
                worker = min(candidates, key=self._load.get, default=None)
            if worker not in self._load or worker in self._paused or self._load[worker] >= self._slots:
                raise Busy("no available slot")
            if session not in self._bindings:
                self._bind(session, worker)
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
