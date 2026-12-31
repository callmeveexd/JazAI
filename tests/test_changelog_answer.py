"""Asking what an update did must be answered from CHANGELOG.md, not by the model."""
import unittest

from app.core import skill_app, updater
from app.ui import settings_page


class AskingAboutTheUpdate(unittest.TestCase):
    def test_wordings_get_the_changelog(self):
        for text in ("what did the update do", "What did the last update change?", "what does this update add",
                     "what was fixed in the update", "what changed since the update",
                     "show me the changelog", "release notes", "hey jazai what did the new version do"):
            with self.subTest(text):
                reply = skill_app.answer(text) or ""
                self.assertIn(updater.current_version(), reply)

    def test_other_updates_are_left_alone(self):
        for text in ("what did the update to my resume do", "update my shopping list", "what changed in the war of 1812"):
            with self.subTest(text):
                self.assertIsNone(skill_app.answer(text))

    def test_the_about_tab_has_this_version_first(self):
        text = settings_page.changelog_text()
        self.assertTrue(text.startswith("## [%s]" % updater.current_version()), text[:60])
