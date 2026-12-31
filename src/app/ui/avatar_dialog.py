"""Choose the orb, import a picture, or put a face together, with a live preview."""
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QColorDialog, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
                               QPushButton, QRadioButton, QVBoxLayout, QWidget)

from app.ui import avatar, sprite


class Preview(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner, self.t = owner, 0.0
        self.setFixedSize(220, 220)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(40)

    def tick(self):
        self.t += 0.04
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#151820"))
        state = self.owner.state.currentData()
        if self.owner.data["kind"] == "orb" or (self.owner.data["kind"] == "picture" and not self.owner.frames):
            sprite.draw_orb_only(p, 110, 110, 68, state, self.t)
        else:
            avatar.paint(p, 110, 110, 68, state, self.t, self.owner.data, self.owner.frames)
        p.end()


class AvatarDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Your avatar")
        self.data = avatar.settings()
        self.chosen = None                  # a picture picked now, not yet saved
        self.frames = []
        if self.data["picture"]:
            try:
                self.frames = avatar.read_picture(avatar.folder() / self.data["picture"])[1]
            except ValueError:
                pass

        layout = QHBoxLayout(self)
        left = QVBoxLayout()
        self.preview = Preview(self)
        self.state = QComboBox()
        for key, label in (("ready", "Ready"), ("listening", "Listening"), ("thinking", "Thinking"),
                           ("speaking", "Speaking"), ("offline", "Offline")):
            self.state.addItem(label, key)
        left.addWidget(self.preview)
        left.addWidget(QLabel("Preview as:"))
        left.addWidget(self.state)
        left.addStretch(1)
        layout.addLayout(left)

        right = QVBoxLayout()
        self.kinds = {}
        for key, label in (("orb", "The JazAI orb"), ("picture", "My own picture"), ("made", "A face I make here")):
            button = QRadioButton(label)
            button.setChecked(self.data["kind"] == key)
            button.toggled.connect(lambda on, k=key: on and self.set_kind(k))
            self.kinds[key] = button
        right.addWidget(self.kinds["orb"])
        right.addWidget(self.kinds["picture"])
        self.import_button = QPushButton("Import picture...")
        self.import_button.clicked.connect(self.pick)
        self.frame = self.combo(avatar.FRAMES, self.data["frame"], lambda v: self.change("picture", "frame", v))
        row = QHBoxLayout()
        row.addWidget(self.import_button)
        row.addWidget(self.frame)
        right.addLayout(row)
        self.note = QLabel("PNG, JPG, GIF, BMP or WebP, up to 8 MB. It stays on this computer.")
        self.note.setWordWrap(True)
        right.addWidget(self.note)
        right.addWidget(self.kinds["made"])
        form = QFormLayout()
        made = self.data["made"]
        for label, key, choices in (("Shape", "shape", avatar.SHAPES), ("Eyes", "eyes", avatar.EYES),
                                    ("Mouth", "mouth", avatar.MOUTHS), ("On top", "topper", avatar.TOPPERS)):
            form.addRow(label, self.combo(choices, made[key], lambda v, k=key: self.change("made", k, v)))
        for label, key in (("Face color...", "color"), ("Eye color...", "eye_color")):
            button = QPushButton(label)
            button.clicked.connect(lambda _checked=False, k=key: self.pick_color(k))
            form.addRow(button)
        right.addLayout(form)
        right.addStretch(1)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        save, cancel = QPushButton("Save"), QPushButton("Cancel")
        save.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)
        buttons.addWidget(save)
        buttons.addWidget(cancel)
        right.addLayout(buttons)
        layout.addLayout(right)

    def done(self, result):
        """Closed by any route: stop the preview and let the dialog and its frames go."""
        super().done(result)
        self.preview.timer.stop()
        self.frames = []
        self.deleteLater()

    def combo(self, choices, value, changed):
        box = QComboBox()
        for key, label in choices.items():
            box.addItem(label, key)
        box.setCurrentIndex(max(0, box.findData(value)))
        box.currentIndexChanged.connect(lambda _i: changed(box.currentData()))
        return box

    def set_kind(self, kind):
        self.data["kind"] = kind

    def change(self, kind, key, value):
        """Changing something about a choice also picks that choice."""
        if kind == "made":
            self.data["made"][key] = value
        else:
            self.data[key] = value
        self.kinds[kind].setChecked(True)

    def pick_color(self, key):
        color = QColorDialog.getColor(QColor(self.data["made"][key]), self)
        if color.isValid():
            self.change("made", key, color.name())

    def pick(self):
        path, _filter = QFileDialog.getOpenFileName(self, "Choose a picture", str(Path.home()),
                                                    "Pictures (*.png *.jpg *.jpeg *.gif *.bmp *.webp)")
        if path:
            self.use_file(path)

    def use_file(self, path):
        try:
            self.frames = avatar.read_picture(path)[1]
        except ValueError as error:
            self.note.setText(str(error))
            return False
        self.chosen = path
        self.note.setText(Path(path).name)
        self.kinds["picture"].setChecked(True)
        return True

    def accept(self):
        if self.data["kind"] == "picture" and not self.frames:
            self.note.setText("Import a picture first, or pick another choice.")
            return
        try:
            if self.chosen:
                kind = self.data["kind"]
                imported = avatar.import_picture(self.chosen, self.data["frame"])
                self.data.update(picture=imported["picture"], kind=kind)
            avatar.save(self.data)
        except (OSError, ValueError) as error:
            self.note.setText("Could not save the avatar: %s" % error)
            return
        super().accept()
