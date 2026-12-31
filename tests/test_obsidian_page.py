import os
import tempfile
import unittest
from pathlib import Path

from app.core import obsidian
from app.core.knowledge_library import KnowledgeLibrary

try:
    from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget
    from app.ui import chat_app
except Exception:
    chat_app = None

NAMES = ("add_obsidian_controls", "obsidian_refresh_status", "obsidian_choose_vault",
         "obsidian_skip_folders", "obsidian_forget", "obsidian_sync_if_due", "obsidian_sync")


@unittest.skipIf(chat_app is None, "PySide6 or the app is not available")
class ObsidianControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = self.tmp.name
        self.vault = Path(self.tmp.name) / "Vault"
        (self.vault / "Private").mkdir(parents=True)
        (self.vault / "Tea.md").write_text("# Brewing\nGreen tea likes cooler water.", encoding="utf-8")
        (self.vault / "Private" / "diary.md").write_text("secret kumquat", encoding="utf-8")
        self.saved = (chat_app.QFileDialog.getExistingDirectory, chat_app.QMessageBox.question,
                      chat_app.QMessageBox.information, chat_app.QInputDialog.getText)
        yes = chat_app.QMessageBox.StandardButton.Yes
        chat_app.QMessageBox.question = staticmethod(lambda *a, **k: yes)
        chat_app.QMessageBox.information = staticmethod(lambda *a, **k: None)
        chat_app.QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: str(self.vault))

        class Fake:
            refreshed = 0

            def run_voice_task(self, function, on_done=None, on_fail=None):
                try:
                    result = function(None)
                except Exception as error:
                    if on_fail:
                        on_fail(error)
                    return
                if on_done:
                    on_done(result)

            def refresh_knowledge_status(self):
                self.refreshed += 1

        for name in NAMES:
            setattr(Fake, name, getattr(chat_app.JazAIWindow, name))
        self.fake = Fake()
        self.fake.knowledge_library = KnowledgeLibrary(Path(self.tmp.name) / "k.sqlite3")
        self.fake.box = QWidget()
        self.fake.add_obsidian_controls(QVBoxLayout(self.fake.box))

    def tearDown(self):
        (chat_app.QFileDialog.getExistingDirectory, chat_app.QMessageBox.question,
         chat_app.QMessageBox.information, chat_app.QInputDialog.getText) = self.saved
        if self.old is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = self.old
        self.tmp.cleanup()

    def test_starts_with_no_vault(self):
        self.assertIn("No Obsidian vault chosen", self.fake.obsidian_status.text())

    def test_choosing_a_vault_imports_it(self):
        self.fake.obsidian_choose_vault()
        self.assertEqual(obsidian.load_settings()["vault"], str(self.vault))
        self.assertEqual(len(self.fake.knowledge_library.search("cooler water")), 1)
        text = self.fake.obsidian_status.text()
        self.assertIn("Read only", text)
        self.assertIn("notes read", text)
        self.assertGreater(self.fake.refreshed, 0)

    def test_declining_the_confirmation_changes_nothing(self):
        chat_app.QMessageBox.question = staticmethod(lambda *a, **k: chat_app.QMessageBox.StandardButton.No)
        self.fake.obsidian_choose_vault()
        self.assertEqual(obsidian.load_settings()["vault"], "")
        self.assertEqual(self.fake.knowledge_library.search("cooler"), [])

    def test_skip_folders_removes_their_notes(self):
        self.fake.obsidian_choose_vault()
        self.assertEqual(len(self.fake.knowledge_library.search("kumquat")), 1)
        chat_app.QInputDialog.getText = staticmethod(lambda *a, **k: ("JazAI, Private", True))
        self.fake.obsidian_skip_folders()
        self.assertEqual(self.fake.knowledge_library.search("kumquat"), [])
        self.assertEqual(obsidian.load_settings()["exclude"], ["JazAI", "Private"])
        self.assertEqual(len(self.fake.knowledge_library.search("cooler")), 1)

    def test_remove_vault_notes(self):
        self.fake.obsidian_choose_vault()
        self.fake.obsidian_forget()
        self.assertEqual(self.fake.knowledge_library.search("cooler"), [])
        self.assertEqual(obsidian.load_settings()["vault"], "")
        self.assertTrue((self.vault / "Tea.md").exists())
        self.assertIn("No Obsidian vault chosen", self.fake.obsidian_status.text().split("\n")[0])

    def test_switching_vaults_replaces_old_notes(self):
        self.fake.obsidian_choose_vault()
        other = Path(self.tmp.name) / "Other"
        other.mkdir()
        (other / "x.md").write_text("only in other vault", encoding="utf-8")
        chat_app.QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: str(other))
        self.fake.obsidian_choose_vault()
        self.assertEqual(self.fake.knowledge_library.search("cooler"), [])
        self.assertEqual(len(self.fake.knowledge_library.search("other vault")), 1)

    def test_sync_without_a_vault_does_nothing(self):
        self.fake.obsidian_sync_if_due()
        self.fake.obsidian_sync(force=True)
        self.assertEqual(self.fake.knowledge_library.stats()["documents"], 0)

    def test_a_missing_vault_reports_instead_of_crashing(self):
        obsidian.save_settings({"vault": str(Path(self.tmp.name) / "gone"), "exclude": []})
        self.fake.obsidian_sync(force=True)
        self.assertIn("Could not read the vault", self.fake.obsidian_status.text())
        self.assertFalse(getattr(self.fake, "obsidian_syncing", False))


if __name__ == "__main__":
    unittest.main(verbosity=2)
