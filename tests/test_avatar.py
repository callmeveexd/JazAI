import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtWidgets import QApplication
    from app.ui import avatar, avatar_dialog, sprite
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "PySide6 is not installed")
class AvatarTests(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        patch = mock.patch.object(sprite, "settings_file", lambda: self.dir / "config" / "sprite.json")
        patch.start()
        self.addCleanup(patch.stop)
        avatar.reload()
        self.addCleanup(avatar.reload)

    def drawn(self, state="ready"):
        image = QImage(160, 160, QImage.Format.Format_ARGB32)
        image.fill(0)
        p = QPainter(image)
        sprite.draw_orb(p, 80, 80, 54, state, 1.0)
        p.end()
        return image

    def picture(self, name="me.png", side=900):
        image = QImage(side, side, QImage.Format.Format_RGB32)
        image.fill(QColor("#ff0000"))
        path = self.dir / name
        self.assertTrue(image.save(str(path)))
        return path

    def test_the_orb_until_something_is_chosen(self):
        self.assertFalse(avatar.active())
        self.assertEqual(avatar.settings()["kind"], "orb")

    def test_an_imported_picture_is_kept_small_and_drawn(self):
        orb = self.drawn()
        data = avatar.import_picture(self.picture())
        self.assertEqual((data["kind"], data["picture"]), ("picture", "picture.png"))
        self.assertEqual(QImage(str(avatar.folder() / "picture.png")).width(), avatar.KEEP_SIDE)
        self.assertTrue(avatar.active())
        now = self.drawn()
        self.assertNotEqual(now, orb)
        self.assertEqual(now.pixelColor(80, 80).name(), "#ff0000")

    def test_every_made_face_draws_in_every_state(self):
        for shape in avatar.SHAPES:
            for eyes, mouth, topper in zip(avatar.EYES, avatar.MOUTHS, avatar.TOPPERS):
                avatar.save({"kind": "made", "made": dict(avatar.MADE, shape=shape, eyes=eyes, mouth=mouth, topper=topper)})
                for state in sprite.STATES:
                    self.assertGreater(self.drawn(state).pixelColor(80, 100).alpha(), 0)

    def test_bad_files_are_refused_and_change_nothing(self):
        (self.dir / "not.png").write_bytes(b"hello")
        (self.dir / "big.png").write_bytes(b"0" * (avatar.MAX_BYTES + 1))
        for name in ("not.png", "big.png", "missing.png"):
            with self.assertRaises(ValueError):
                avatar.import_picture(self.dir / name)
        with self.assertRaises(ValueError):
            avatar.import_picture(self.picture("wide.png", avatar.MAX_SIDE + 1))
        self.assertFalse(avatar.active())

    def test_edited_or_damaged_settings_fall_back(self):
        avatar.save({"kind": "picture", "picture": "../../secret.png"})
        self.assertIsNone(avatar.settings()["picture"])
        self.assertFalse(avatar.active())                    # no picture there: the orb
        (avatar.folder() / "avatar.json").write_text("{broken", encoding="utf-8")
        avatar.reload()
        self.assertFalse(avatar.active())

    def test_damaged_values_do_not_stop_the_start(self):
        avatar.folder().mkdir(parents=True)
        (avatar.folder() / "avatar.json").write_text('{"frame": [1], "made": {"shape": {}, "eyes": []}}', encoding="utf-8")
        self.assertEqual(avatar.settings()["frame"], "circle")
        self.assertEqual(avatar.settings()["made"], avatar.MADE)

    def test_an_animation_too_big_to_play_is_refused(self):
        frame = QImage(64, 64, QImage.Format.Format_RGB32)
        frame.fill(QColor("#ff0000"))
        path = self.dir / "anim.gif"
        # Two 1x1 GIF frames; the limit is lowered so the test stays quick.
        one = b"!\xf9\x04\x00\x05\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00"
        path.write_bytes(b"GIF89a\x01\x00\x01\x00\x80\x00\x00\xff\x00\x00\x00\x00\x00" + one + one + b";")
        self.assertEqual(len(avatar.read_picture(path)[1]), 2)
        with mock.patch.object(avatar, "MAX_ANIMATION_PIXELS", 1):
            with self.assertRaises(ValueError):
                avatar.read_picture(path)

    def test_a_closed_dialog_is_let_go(self):
        from PySide6.QtCore import QCoreApplication, QEvent
        from PySide6.QtWidgets import QWidget
        owner = QWidget()
        dialog = avatar_dialog.AvatarDialog(owner)
        dialog.reject()
        self.assertFalse(dialog.preview.timer.isActive())
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.assertEqual(owner.findChildren(avatar_dialog.AvatarDialog), [])

    def test_the_dialog_saves_only_on_save(self):
        dialog = avatar_dialog.AvatarDialog()
        self.assertTrue(dialog.use_file(str(self.picture())))
        dialog.reject()
        self.assertFalse(avatar.folder().exists())
        dialog = avatar_dialog.AvatarDialog()
        dialog.use_file(str(self.picture()))
        dialog.accept()
        self.assertEqual(avatar.settings()["kind"], "picture")
        dialog = avatar_dialog.AvatarDialog()
        dialog.kinds["orb"].setChecked(True)
        dialog.accept()
        self.assertFalse(avatar.active())


if __name__ == "__main__":
    unittest.main()
