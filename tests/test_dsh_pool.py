import secrets
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor

from dsh_pool import BindingFile, Busy, Session, WorkerPool


GROUP = Session("bot", "group", "room")
PRIVATE = Session("bot", "private", "room")
OTHER = Session("other", "group", "room")


class RestartTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "xcw-bindings.json"
        self.key = secrets.token_bytes(32)
        self.scope = Session("synthetic-bot", "group", "synthetic-room")
        with self.pool().turn(self.scope) as worker:
            self.assertEqual(worker, "a")

    def pool(self, workers=("a", "b")):
        return WorkerPool(workers, store=BindingFile(self.path, self.key))

    def test_restart_and_redaction(self):
        raw = self.path.read_text()
        for value in (*self.scope, self.key.hex()):
            self.assertNotIn(value, raw)
        with self.pool(("b", "a")).turn(self.scope) as worker:
            self.assertEqual(worker, "a")

    def test_removed_worker_requires_explicit_close(self):
        pool = self.pool(["b"])
        with self.assertRaises(Busy), pool.turn(self.scope):
            self.fail("unexpected migration")
        pool.close_session(self.scope)
        with self.pool(["b"]).turn(self.scope) as worker:
            self.assertEqual(worker, "b")

    def test_wrong_key(self):
        self.key = secrets.token_bytes(32)
        with self.assertRaises(ValueError):
            self.pool()

    def test_modified_worker(self):
        self.path.write_text(self.path.read_text().replace('"a"', '"b"'))
        with self.assertRaises(ValueError):
            self.pool()

    def test_failed_write_preserves_existing_state(self):
        pool = self.pool()
        original = self.path.read_bytes()
        with patch("dsh_pool.os.replace", side_effect=OSError):
            with self.assertRaises(OSError), pool.turn(PRIVATE):
                self.fail("uncommitted assignment")
            with self.assertRaises(OSError):
                pool.close_session(self.scope)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        pool.set_available("a", False)
        with self.assertRaises(Busy), pool.turn(self.scope):
            self.fail("lost binding")
        with pool.turn(PRIVATE) as worker:
            self.assertEqual(worker, "b")


class PoolTests(unittest.TestCase):
    def setUp(self):
        self.pool = WorkerPool(["a", "b"], slots=2)

    def reserve(self, scope):
        with self.pool.turn(scope) as worker:
            return worker

    def test_scope_and_affinity(self):
        self.assertEqual(self.reserve(GROUP), "a")
        self.assertEqual(self.reserve(PRIVATE), "b")
        self.assertEqual(self.reserve(PRIVATE), "b")
        with self.pool.turn(GROUP):
            self.assertEqual(self.reserve(OTHER), "b")

    def test_least_loaded_even_when_next_in_rotation_is_busy(self):
        with self.pool.turn(GROUP):
            self.assertEqual(self.reserve(PRIVATE), "b")
            self.assertEqual(self.reserve(OTHER), "b")

    def test_concurrent_duplicate_and_close(self):
        with self.pool.turn(GROUP), ThreadPoolExecutor(1) as executor:
            future = executor.submit(self.reserve, GROUP)
            with self.assertRaises(Busy):
                future.result(timeout=2)
            with self.assertRaises(Busy):
                self.pool.close_session(GROUP)
        self.pool.close_session(GROUP)
        self.assertEqual(self.reserve(GROUP), "b")

    def test_pause_keeps_history_on_original_worker(self):
        self.assertEqual(self.reserve(GROUP), "a")
        self.pool.set_available("a", False)
        with self.assertRaises(Busy):
            self.reserve(GROUP)
        self.assertEqual(self.reserve(PRIVATE), "b")
        self.pool.set_available("a", True)
        self.assertEqual(self.reserve(GROUP), "a")

    def test_exception_releases_capacity(self):
        self.pool = WorkerPool(["a"])
        with self.assertRaises(RuntimeError):
            with self.pool.turn(GROUP):
                with self.assertRaises(Busy):
                    self.reserve(PRIVATE)
                raise RuntimeError("interrupted")
        self.assertEqual(self.reserve(PRIVATE), "a")

    def test_binding_limit_never_evicts_existing_session(self):
        self.pool = WorkerPool(["a"], max_sessions=1)
        self.reserve(GROUP)
        with self.assertRaises(Busy):
            self.reserve(PRIVATE)
        self.assertEqual(self.reserve(GROUP), "a")
        self.pool.close_session(GROUP)
        self.assertEqual(self.reserve(PRIVATE), "a")

    def test_invalid_configuration_and_scope(self):
        for names in ([], ["a", "a"], [""], "ab"):
            with self.assertRaises(ValueError):
                WorkerPool(names)
        with self.assertRaises(ValueError):
            self.reserve(Session("bot", "group", ""))
