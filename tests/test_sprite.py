import os
import tempfile
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication
    from app.ui import sprite
except Exception:
    sprite = None


@unittest.skipIf(sprite is None, "PySide6 not available")
class SpriteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = self.tmp.name

    def tearDown(self):
        if self.old is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = self.old
        self.tmp.cleanup()

    def image_of(self, widget):
        image = QImage(widget.size(), QImage.Format.Format_ARGB32)
        image.fill(0)
        widget.render(image)
        return image

    def test_every_state_paints_a_face(self):
        orb = sprite.SpriteWidget()
        images = {}
        for state in sprite.STATES:
            orb.set_state(state)
            images[state] = self.image_of(orb)
            seen = {images[state].pixel(x, y) for x in range(0, 76, 2) for y in range(0, 76, 2)}
            self.assertGreater(len(seen), 8, state)
        self.assertNotEqual(images["ready"], images["speaking"])
        self.assertNotEqual(images["ready"], images["offline"])

    def test_timer_rules(self):
        orb = sprite.SpriteWidget()
        self.assertFalse(orb._timer.isActive())
        orb.show()
        orb.set_state("thinking")
        self.assertEqual(orb._timer.interval(), 40)
        orb.set_state("ready")
        self.assertEqual(orb._timer.interval(), 100)
        orb.set_state("offline")
        self.assertFalse(orb._timer.isActive())
        orb.set_state("speaking")
        orb.hide()
        self.assertFalse(orb._timer.isActive())

    def test_settings_roundtrip_and_validation(self):
        self.assertEqual(sprite.load_settings()["size"], 160)
        sprite.save_settings(x=10, y=20, size=240, open=True, header_view="orb")
        data = sprite.load_settings()
        self.assertEqual((data["x"], data["y"], data["size"], data["open"], data["header_view"]), (10, 20, 240, True, "orb"))
        sprite.settings_file().write_text('{"size": 99999, "header_view": "cube", "x": "left", "on_top": 0}', encoding="utf-8")
        data = sprite.load_settings()
        self.assertEqual((data["size"], data["header_view"], data["x"], data["on_top"]), (160, "ring", None, False))
        sprite.settings_file().write_text("not json", encoding="utf-8")
        self.assertEqual(sprite.load_settings()["size"], 160)

    def test_window_caption_shows_then_fades(self):
        window = sprite.SpriteWindow()
        window.show()
        self.assertEqual(window.caption_alpha(), 0.0)
        window.say("Hello there, this is a reply. " * 20)
        self.assertLessEqual(len(window.caption), 240)
        self.assertEqual(window.caption_alpha(), 1.0)
        with_caption = self.image_of(window)
        window.caption_until = time.monotonic() + 0.5
        self.assertAlmostEqual(window.caption_alpha(), 0.5, delta=0.1)
        window.caption_until = time.monotonic() - 1
        self.assertEqual(window.caption_alpha(), 0.0)
        self.assertNotEqual(with_caption, self.image_of(window))
        window.close()

    def test_window_resizes_remembers_and_hides(self):
        window = sprite.SpriteWindow()
        window.show()
        hidden = []
        window.hidden_by_user.connect(lambda: hidden.append(True))
        window.set_size(240)
        self.assertEqual((window.width(), window.height()), (240, 360))
        self.assertEqual(sprite.load_settings()["size"], 240)
        window.set_on_top(False)
        self.assertFalse(sprite.load_settings()["on_top"])
        self.assertTrue(window.isVisible())
        window.move(33, 44)
        window.hide_by_user()
        self.assertFalse(window.isVisible())
        self.assertEqual(hidden, [True])
        self.assertEqual((sprite.load_settings()["x"], sprite.load_settings()["y"]), (33, 44))
        window.close()

    def test_header_switches_and_emits(self):
        from app.ui import hud
        header = hud.HudHeader("qwen3.5:2b")
        got, said, asked = [], [], []
        header.state_changed.connect(got.append)
        header.caption.connect(said.append)
        header.sprite_requested.connect(lambda: asked.append(1))
        self.assertEqual(header.view, "ring")
        header.toggle_view()
        self.assertEqual((header.view, header.view_button.text()), ("orb", "Show ring"))
        self.assertEqual(sprite.load_settings()["header_view"], "orb")
        self.assertEqual(header.stack.currentWidget(), header.orb)
        header.set_state("thinking")
        self.assertEqual(got, ["thinking"])
        self.assertEqual(header.orb.state, "thinking")
        header.say("hi")
        self.assertEqual(said, ["hi"])
        header.pop_button.click()
        self.assertEqual(asked, [1])
        self.assertEqual(hud.HudHeader("m").view, "orb")        # remembered


if __name__ == "__main__":
    unittest.main()
