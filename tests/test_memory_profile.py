import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

core = Path(__file__).resolve().parents[1] / "src" / "app" / "core"
sys.path.insert(0, str(core))

import memory_profile as mp
import engine as engine_module


class FakeMemory:
    def __init__(self, overrides=None, directives=()):
        self.overrides = overrides or {}
        self.directives = list(directives)
        self.updated = []
        self.created = []
        self.retained = []

    def get_bank_config(self, bank_id):
        return {"bank_id": bank_id, "config": {}, "overrides": self.overrides}

    def update_bank_config(self, bank_id, **kwargs):
        self.updated.append(kwargs)
        self.overrides.update(kwargs)

    def list_directives(self, bank_id):
        return {"items": [{"name": n} for n in self.directives]}

    def create_directive(self, bank_id, name, content, priority=0):
        self.created.append(name)
        self.directives.append(name)

    def retain(self, **kwargs):
        self.retained.append(kwargs)


class LabelTests(unittest.TestCase):
    def test_labels_are_cleaned(self):
        self.assertEqual(mp.clean_label("  Living Room! "), "living-room")
        self.assertEqual(mp.clean_label("A/B:C"), "a-b-c")
        self.assertIsNone(mp.clean_label("***"))
        self.assertIsNone(mp.clean_label(None))
        self.assertIsNone(mp.clean_label(42))
        self.assertEqual(len(mp.clean_label("x" * 200)), mp.MAX_LABEL)

    def test_default_tags_keep_the_old_two_and_add_the_device(self):
        tags = mp.scope_tags(mp.default_scope())
        self.assertEqual(tags, ["jazai", "user-conversation", "device:desktop"])

    def test_full_scope_tags(self):
        scope = mp.make_scope("Sam", "Lite Board", "Kitchen")
        self.assertEqual(mp.scope_tags(scope), [
            "jazai", "user-conversation",
            "person:sam", "device:lite-board", "room:kitchen"])

    def test_blank_device_falls_back_to_desktop(self):
        self.assertEqual(mp.make_scope(device="  ")["device"], "desktop")


class EventTextTests(unittest.TestCase):
    when = datetime(2026, 12, 22, 14, 3)

    def test_default_line(self):
        text = mp.event_text("I like green tea", self.when, mp.default_scope())
        self.assertEqual(
            text,
            "On 2026-12-22 at 14:03, the user said on the desktop: I like green tea")

    def test_person_and_room(self):
        scope = mp.make_scope("Sam", "lite", "kitchen")
        text = mp.event_text("Lights off", self.when, scope)
        self.assertEqual(
            text, "On 2026-12-22 at 14:03, sam said on the lite in the kitchen: Lights off")

    def test_context_names_where(self):
        ctx = mp.event_context(mp.make_scope("Sam", "lite", "kitchen"))
        self.assertIn("on the lite", ctx)
        self.assertIn("in the kitchen", ctx)
        self.assertIn("by sam", ctx)


class ApplyProfileTests(unittest.TestCase):
    def test_fresh_bank_gets_missions_and_every_directive(self):
        mem = FakeMemory()
        changed = mp.apply_profile(mem, "jazai-x")
        self.assertEqual(mem.updated[0]["retain_mission"], mp.RETAIN_MISSION)
        self.assertEqual(mem.updated[0]["reflect_mission"], mp.REFLECT_MISSION)
        self.assertEqual(len(mem.created), len(mp.DIRECTIVES))
        self.assertIn("directive:never-invent", changed)

    def test_second_run_changes_nothing(self):
        mem = FakeMemory()
        mp.apply_profile(mem, "jazai-x")
        mem.updated.clear(); mem.created.clear()
        self.assertEqual(mp.apply_profile(mem, "jazai-x"), [])
        self.assertEqual((mem.updated, mem.created), ([], []))

    def test_old_default_reflect_mission_is_replaced(self):
        mem = FakeMemory({"reflect_mission": mp.OLD_DEFAULT_MISSION})
        mp.apply_profile(mem, "jazai-x")
        self.assertEqual(mem.overrides["reflect_mission"], mp.REFLECT_MISSION)

    def test_a_mission_you_wrote_is_kept(self):
        mem = FakeMemory({"reflect_mission": "mine", "retain_mission": "mine too"})
        mp.apply_profile(mem, "jazai-x")
        self.assertEqual(mem.updated, [])
        self.assertEqual(mem.overrides["reflect_mission"], "mine")

    def test_existing_directive_is_left_alone(self):
        mem = FakeMemory(directives=["no-secrets"])
        mp.apply_profile(mem, "jazai-x")
        self.assertNotIn("no-secrets", mem.created)
        self.assertEqual(len(mem.created), len(mp.DIRECTIVES) - 1)

    def test_directive_names_are_unique_and_secrets_rule_exists(self):
        names = [d[0] for d in mp.DIRECTIVES]
        self.assertEqual(len(names), len(set(names)))
        self.assertIn("no-secrets", names)


class EngineIntegrationTests(unittest.TestCase):
    def make_engine(self, memory):
        engine = engine_module.JazAIEngine.__new__(engine_module.JazAIEngine)
        engine.memory = memory
        engine.bank_id = "jazai-" + "0" * 32
        engine.observation_enabled = True
        engine.memory_initialized = True
        engine.memory_scope = mp.default_scope()
        engine.profile_applied = True
        return engine

    def test_remember_sends_tags_context_timestamp_and_dated_text(self):
        mem = FakeMemory()
        engine = self.make_engine(mem)
        engine.set_memory_scope(person="Sam", device="Lite", room="Kitchen")
        self.assertTrue(engine.remember("I like green tea"))
        sent = mem.retained[0]
        self.assertIn("person:sam", sent["tags"])
        self.assertIn("room:kitchen", sent["tags"])
        self.assertIn("jazai", sent["tags"])
        self.assertTrue(sent["content"].endswith(": I like green tea"))
        self.assertIn("sam said on the lite in the kitchen", sent["content"])
        self.assertIsNotNone(sent["timestamp"])
        self.assertIn("kitchen", sent["context"])

    def test_remember_still_stores_only_the_user_message(self):
        mem = FakeMemory()
        engine = self.make_engine(mem)
        engine.remember("hello")
        self.assertEqual(len(mem.retained), 1)

    def test_lock_still_blocks_storage(self):
        mem = FakeMemory()
        engine = self.make_engine(mem)
        engine.observation_enabled = False
        self.assertFalse(engine.remember("secret"))
        self.assertEqual(mem.retained, [])

    def test_engine_without_scope_attribute_still_works(self):
        mem = FakeMemory()
        engine = self.make_engine(mem)
        del engine.memory_scope
        self.assertTrue(engine.remember("hi"))
        self.assertIn("device:desktop", mem.retained[0]["tags"])

    def test_profile_failure_never_blocks_the_bank(self):
        mem = Mock()
        mem.get_bank_config.return_value = {"overrides": {}}
        mem.update_bank_config.side_effect = RuntimeError("config api off")
        engine = self.make_engine(mem)
        engine.profile_applied = False
        engine._apply_memory_profile()
        self.assertTrue(engine.profile_applied)

    def test_profile_is_applied_once_per_start(self):
        mem = FakeMemory()
        engine = self.make_engine(mem)
        engine.profile_applied = False
        engine._apply_memory_profile()
        count = len(mem.created)
        engine._apply_memory_profile()
        self.assertEqual(len(mem.created), count)


if __name__ == "__main__":
    unittest.main(verbosity=2)
