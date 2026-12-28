import copy
import os
import sys
import threading
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
try:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from app.ui import companion_network_panel as panel
except Exception:
    panel = None


def defaults():
    return {"enabled": False, "network": False, "devices": {"a": {"name": "n", "hash": "h"}}, "port": 3920, "remote": False, "remote_port": 3921}


@unittest.skipIf(panel is None, "PySide6 not available")
class Panel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make(self, tailscale=None):
        self.store = defaults()
        self.changes = []
        tailscale = tailscale or (lambda: {"installed": True, "running": True, "name": "pc.tail1.ts.net", "ips": [], "note": "Tailscale is connected."})
        return panel.CompanionNetworkPanel(lambda: self.changes.append(1), load=lambda: copy.deepcopy(self.store),
                                           save=lambda s: self.store.update(copy.deepcopy(s)),
                                           tailscale=tailscale, addresses=lambda: ["192.168.1.9", "192.168.137.1"])

    def test_starts_from_the_saved_settings(self):
        p = self.make()
        self.assertEqual(p.port_box.value(), 3920)
        self.assertFalse(p.remote_box.isChecked())
        self.assertIn("off", p.commands_view.toPlainText())

    def test_changing_the_port_saves_and_restarts_the_link(self):
        p = self.make()
        p.port_box.setValue(4001)
        p.apply_button.click()
        self.assertEqual(self.store["port"], 4001)
        self.assertEqual(self.changes, [1])
        self.assertIn("4001", p.port_status.text())
        self.assertIn("a", self.store["devices"])               # pairings are untouched

    def test_the_port_cannot_clash_with_the_tunnel_port(self):
        p = self.make()
        p.port_box.setValue(3921)
        p.apply_button.click()
        self.assertEqual(self.store["port"], 3920)
        self.assertEqual(self.changes, [])
        self.assertIn("different", p.port_status.text())

    def test_the_phone_path_is_off_until_ticked_and_shows_commands(self):
        p = self.make()
        p.remote_box.setChecked(True)
        self.assertTrue(self.store["remote"])
        self.assertEqual(self.changes, [1])
        text = p.commands_view.toPlainText()
        self.assertIn("tailscale funnel --bg 3921", text)
        self.assertIn("tailscale funnel reset", text)
        self.assertIn("never runs these", text)
        p.remote_box.setChecked(False)
        self.assertFalse(self.store["remote"])

    def test_tunnel_port_follows_the_spin_box(self):
        p = self.make()
        p.remote_box.setChecked(True)
        self.changes.clear()
        p.remote_port_box.setValue(4100)
        self.assertEqual(self.store["remote_port"], 4100)
        self.assertEqual(self.changes, [1])
        self.assertIn("4100", p.commands_view.toPlainText())
        p.remote_port_box.setValue(3920)                         # same as the main port: ignored
        self.assertEqual(self.store["remote_port"], 4100)

    def click_and_wait(self, p):
        p.check_button.click()
        for _ in range(3000):
            self.app.processEvents()
            if p.check_button.isEnabled():
                return
            time.sleep(0.01)
        self.fail("no answer")

    def test_a_slow_lookup_does_not_freeze_the_window(self):
        gate = threading.Event()
        p = self.make(tailscale=lambda: gate.wait(30) and {"note": "Tailscale is connected."})
        began = time.time()
        p.check_button.click()
        self.assertLess(time.time() - began, 10)
        gate.set()
        for _ in range(3000):
            self.app.processEvents()
            if "connected" in p.addresses_view.toPlainText():
                break
            time.sleep(0.01)
        self.assertIn("Tailscale is connected.", p.addresses_view.toPlainText())

    def test_a_locked_settings_file_is_reported(self):
        p = self.make()

        def locked(settings):
            raise PermissionError(13, "Access is denied")
        p._save = locked
        p.port_box.setValue(4001)
        p.apply_port()
        self.assertIn("Could not save", p.port_status.text())
        p.remote_toggled(True)
        p.remote_port_changed(4100)
        self.assertEqual(self.changes, [])

    def test_typing_a_tunnel_port_restarts_the_link_once(self):
        p = self.make()
        p.remote_box.setChecked(True)
        self.changes.clear()
        edit = p.remote_port_box.lineEdit()
        edit.selectAll()
        QTest.keyClicks(edit, "39215")
        self.assertEqual(self.changes, [])
        QTest.keyClick(edit, Qt.Key_Return)
        self.assertEqual((self.changes, self.store["remote_port"]), ([1], 39215))

    def test_addresses_list(self):
        p = self.make()
        self.click_and_wait(p)
        text = p.addresses_view.toPlainText()
        self.assertIn("192.168.1.9  (your home network)", text)
        self.assertIn("192.168.137.1", text)
        self.assertIn("Tailscale name: pc.tail1.ts.net", text)

    def test_addresses_when_tailscale_is_missing(self):
        p = self.make(tailscale=lambda: {"installed": False, "running": False, "name": "", "ips": [], "note": "Tailscale is not installed on this computer."})
        self.click_and_wait(p)
        self.assertIn("not installed", p.addresses_view.toPlainText())

    def test_the_panel_never_runs_anything(self):
        source = (Path(panel.__file__)).read_text(encoding="utf-8")
        for word in ("subprocess", "os.system", "Popen"):
            self.assertNotIn(word, source)


if __name__ == "__main__":
    unittest.main()
