"""Where JazAI's own code is: next to this folder in the repository, or packed inside the finished exe."""
import sys
from pathlib import Path

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
RAZ, SRC = ROOT / "raz", ROOT / "src"


def prepare():
    for folder in (str(SRC), str(RAZ)):
        if folder not in sys.path:
            sys.path.insert(0, folder)
