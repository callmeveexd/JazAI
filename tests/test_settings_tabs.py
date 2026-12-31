"""Settings has five tabs; the Wiki permissions are enforced; folders can be added and removed."""
import json
import unittest
from unittest import mock

from PySide6.QtWidgets import QApplication, QMessageBox

import test_window
from app.core import commands, zim_library
from app.ui import chat_app, settings_page


class SettingsTabTests(test_window.WindowTests):
    def test_five_tabs_and_no_monitor_page(self):
        tabs = self.window.pages.widget(2)
        self.assertEqual(tuple(tabs.tabText(i) for i in range(tabs.count())), settings_page.TABS)
        self.assertEqual([b.text() for b in self.window.nav_buttons],
                         ["Chat", "Brain", "Settings", "Knowledge Library", "Browser"])

    def test_switched_off_means_off(self):
        self.addCleanup(lambda: zim_library.permissions_file().unlink(missing_ok=True))
        for key in ("search", "download"):
            zim_library.save_permission(key, False)
        search = self.window.knowledge_library.search_kiwix_catalog = mock.Mock()
        self.window.chat_input.setText("find zim for first aid")
        self.window.send_message()
        QApplication.processEvents()
        search.assert_not_called()
        with mock.patch.object(QMessageBox, "question") as box, mock.patch.object(chat_app.JazAIWindow, "run_download") as run:
            self.window.download_zim({"title": "t", "name": "t.zim", "size": 1, "url": "https://download.kiwix.org/t.zim"})
        box.assert_not_called()
        run.assert_not_called()

    def test_a_damaged_permission_file_allows_nothing(self):
        path = zim_library.permissions_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        path.write_text("{broken", encoding="utf-8")
        self.assertFalse(any(zim_library.load_permissions().values()))

    def test_add_and_remove_a_folder(self):
        name = settings_page.add_folder("/some/My_Work")
        self.assertEqual(name, "work")
        self.assertIn(name, commands.load_targets()["folders"])
        commands.save_approved({"folder:" + name})
        settings_page.remove_folder(name)
        self.assertNotIn(name, commands.load_targets()["folders"])
        self.assertNotIn("folder:" + name, commands.load_approved())
        json.loads(commands.ensure_targets_file().read_text(encoding="utf-8-sig"))


for _name in dir(test_window.WindowTests):          # only its set-up is wanted here, not its tests again
    if _name.startswith("test") and _name not in vars(SettingsTabTests):
        setattr(SettingsTabTests, _name, None)

if __name__ == "__main__":
    unittest.main()
