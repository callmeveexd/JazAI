import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication
    from app.ui import sprite
except Exception:
    sprite = None


def mouse(kind, pos, button=Qt.MouseButton.LeftButton, buttons=Qt.MouseButton.LeftButton):
    return QMouseEvent(kind, QPointF(pos), QPointF(pos), button, buttons, Qt.KeyboardModifier.NoModifier)


@unittest.skipIf(sprite is None, "PySide6 not available")
class QuickChatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = self.tmp.name
        self.orb = sprite.SpriteWindow()
        self.orb.show()

    def tearDown(self):
        self.orb.close()
        if self.old is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = self.old
        self.tmp.cleanup()

    def click(self):
        p = QPoint(20, 20)
        self.orb.mousePressEvent(mouse(QEvent.Type.MouseButtonPress, p))
        self.orb.mouseReleaseEvent(mouse(QEvent.Type.MouseButtonRelease, p, buttons=Qt.MouseButton.NoButton))

    def test_a_click_opens_and_closes_the_panel(self):
        self.click()
        self.assertTrue(self.orb.quick.isVisible())
        self.click()
        self.assertFalse(self.orb.quick.isVisible())

    def test_dragging_moves_the_orb_without_opening_the_panel(self):
        start = self.orb.pos()
        self.orb.mousePressEvent(mouse(QEvent.Type.MouseButtonPress, QPoint(20, 20)))
        self.orb.mouseMoveEvent(mouse(QEvent.Type.MouseMove, QPoint(80, 90), button=Qt.MouseButton.NoButton))
        self.orb.mouseReleaseEvent(mouse(QEvent.Type.MouseButtonRelease, QPoint(80, 90), buttons=Qt.MouseButton.NoButton))
        self.assertFalse(self.orb.quick.isVisible())
        self.assertNotEqual(self.orb.pos(), start)

    def test_typing_sends_the_message_up(self):
        got = []
        self.orb.quick.submitted.connect(got.append)
        self.orb.quick.input.setText("  what time is it  ")
        self.orb.quick.send()
        self.orb.quick.send()
        self.assertEqual(got, ["what time is it"])
        self.assertEqual(self.orb.quick.input.text(), "")

    def test_replies_show_in_full_and_status_follows_state(self):
        long = "word " * 100
        self.orb.say(long)
        self.assertEqual(self.orb.quick.reply.toPlainText(), long.strip())
        self.orb.set_state("thinking")
        self.assertEqual(self.orb.quick.status.text(), "Thinking...")
        self.orb.set_state("ready")
        self.assertEqual(self.orb.quick.status.text(), "")

    def test_talk_button_follows_voice_and_signals(self):
        events = []
        self.orb.quick.talk_pressed.connect(lambda: events.append("down"))
        self.orb.quick.talk_released.connect(lambda: events.append("up"))
        self.assertFalse(self.orb.quick.talk.isEnabled())
        self.orb.quick.set_voice(True)
        self.assertTrue(self.orb.quick.talk.isEnabled())
        self.orb.quick.talk.pressed.emit()
        self.orb.quick.talk.released.emit()
        self.assertEqual(events, ["down", "up"])

    def test_panel_stays_on_screen_and_hides_with_the_orb(self):
        self.click()
        area = QApplication.primaryScreen().availableGeometry()
        self.assertTrue(area.contains(self.orb.quick.geometry().topLeft()))
        self.orb.hide_by_user()
        self.assertFalse(self.orb.quick.isVisible())

    def test_double_click_does_not_leave_the_panel_open(self):
        p = QPoint(20, 20)
        seen = []
        self.orb.activate_requested.connect(lambda: seen.append(1))
        self.click()
        self.orb.mousePressEvent(mouse(QEvent.Type.MouseButtonPress, p))
        self.orb.mouseDoubleClickEvent(mouse(QEvent.Type.MouseButtonDblClick, p))
        self.orb.mouseReleaseEvent(mouse(QEvent.Type.MouseButtonRelease, p, buttons=Qt.MouseButton.NoButton))
        self.assertEqual(seen, [1])
        self.assertFalse(self.orb.quick.isVisible())


if __name__ == "__main__":
    unittest.main()
