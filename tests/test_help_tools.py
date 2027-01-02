"""Every wording that .help tools shows must really be understood."""
import os
import tempfile
import unittest
from datetime import datetime
from unittest import mock

from app.core import (wiki_practice, agenda, commands, guide_lookup, help_tools, home, home_actions, obsidian_write, reminders,
                      skills, subtasks, teardown, web_lookup, zim_library)
from app.core import learned

ENTITIES = {"light.kitchen": "Kitchen light", "lock.front_door": "Front door"}


class HelpTests(unittest.TestCase):
    def test_how_it_is_asked_for(self):
        for said in (".help tools", ".help", "/help", "help tools", "What can you do?"):
            self.assertTrue(help_tools.asked(said), said)
        for said in ("help me with my taxes", "what can you do about a flat tire"):
            self.assertFalse(help_tools.asked(said), said)

    def test_every_example_is_understood(self):
        now = datetime(2026, 1, 5, 9, 0)
        parsers = (subtasks.parse, lambda s: subtasks.asks_to_stop(s) or None, lambda s: obsidian_write.parse(s), lambda s: reminders.parse(s, now), lambda s: agenda.parse(s, now),
                   lambda s: home_actions.parse(s, ENTITIES, set(ENTITIES)), lambda s: home.parse(s, ENTITIES),
                   teardown.parse, guide_lookup.parse, web_lookup.parse, learned.command, wiki_practice.parse,
                   lambda s: commands.parse(s, {"apps": {"notepad": "notepad.exe"}}))
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        parsers += (skills.answer,)
        with mock.patch.object(zim_library, "archives", return_value=["a.zim"]), \
                mock.patch.dict(os.environ, {"LOCALAPPDATA": folder.name}):
            for heading, _note, examples in help_tools.EXAMPLES:
                for example in examples:
                    with self.subTest(example=example):
                        self.assertTrue(any(parse(example) is not None for parse in parsers), example)


if __name__ == "__main__":
    unittest.main()
