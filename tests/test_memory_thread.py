import threading
import unittest
from unittest import mock

from app.core import engine as engine_module


class FakeHindsight:
    created_on = None
    calls_on = []

    def __init__(self, **kwargs):
        FakeHindsight.created_on = threading.get_ident()
        FakeHindsight.calls_on = []
        self.closed_on = None

    def get_bank_config(self, bank_id):
        FakeHindsight.calls_on.append(threading.get_ident())
        return {}

    def close(self):
        self.closed_on = threading.get_ident()
        FakeHindsight.calls_on.append(self.closed_on)


class MemoryThreadTests(unittest.TestCase):

    def test_all_memory_calls_use_the_same_thread(self):
        with mock.patch.object(engine_module, "Hindsight", FakeHindsight):
            memory = engine_module._ThreadBoundMemory(
                lambda: engine_module.Hindsight(base_url="x")
            )
            threads = [
                threading.Thread(target=memory.get_bank_config, kwargs={"bank_id": "b"})
                for _ in range(3)
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            memory.close()

        used = set(FakeHindsight.calls_on) | {FakeHindsight.created_on}
        self.assertEqual(len(used), 1)
        self.assertNotIn(threading.get_ident(), used)

    def test_errors_from_the_client_reach_the_caller(self):
        class Failing(FakeHindsight):
            def get_bank_config(self, bank_id):
                raise ValueError("boom")

        memory = engine_module._ThreadBoundMemory(lambda: Failing())
        with self.assertRaises(ValueError):
            memory.get_bank_config(bank_id="b")
        memory.close()


if __name__ == "__main__":
    unittest.main()
