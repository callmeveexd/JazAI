"""The simulator's speaker, with a stand-in for the sound card."""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
try:
    from PySide6.QtWidgets import QApplication
    from app.ui import companion_sim as sim
except Exception:
    sim = None


class Card:
    """Takes what fits, like QAudioSink's device; the rest of a write is not kept."""

    def __init__(self, size):
        self.size, self.held, self.heard = size, 0, b""

    def bytesFree(self):
        return self.size - self.held

    def write(self, data):
        taken = data[:self.bytesFree()]
        self.held += len(taken)
        self.heard += taken
        return len(taken)

    def stop(self):
        pass


@unittest.skipIf(sim is None, "PySide6 not available")
class Speaker(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_a_long_sentence_is_not_cut_off(self):
        speaker, card = sim.Speaker(), Card(1001)
        speaker.sink = speaker.io = card
        sound = bytes(range(250)) * 40
        for i in range(0, len(sound), 512):
            speaker.write(sound[i:i + 512])
        for _ in range(50):                      # the card plays, the timer fills it up again
            card.held = 0
            getattr(speaker, "_pump", lambda: None)()
        self.assertEqual(card.heard, sound)

    def test_stopping_throws_the_rest_away(self):
        speaker, card = sim.Speaker(), Card(10)
        speaker.sink = speaker.io = card
        speaker.write(b"x" * 100)
        speaker.stop()
        self.assertFalse(speaker.waiting)
        self.assertFalse(speaker.timer.isActive())


if __name__ == "__main__":
    unittest.main()
