import unittest
from concurrent.futures import ThreadPoolExecutor

from dsh_pool import Busy, Session, WorkerPool


GROUP = Session("bot", "group", "room")
PRIVATE = Session("bot", "private", "room")
OTHER = Session("other", "group", "room")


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
