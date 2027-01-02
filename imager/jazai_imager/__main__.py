"""python -m jazai_imager   (from the imager folder)"""
import sys

from jazai_imager import places

places.prepare()

from PySide6.QtWidgets import QApplication  # noqa: E402

from app.core import platform_support  # noqa: E402
from jazai_imager import ui  # noqa: E402


def main():
    app = QApplication(sys.argv)
    window = ui.Window(platform_support.local_dir() / "imager")
    window.show()
    window.raz.look()
    window.board.look()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
