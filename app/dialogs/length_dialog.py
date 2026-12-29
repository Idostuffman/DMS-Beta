"""Asks for a number of frames, and says what it means in seconds."""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QSpinBox, QVBoxLayout

TEXTS = {
    "length": ("Change the Clip's Length", "All keys move along, so the whole motion gets slower or faster.", "New length:"),
    "pause": ("Add a Pause", "The pose at the playhead stays for this long. Everything after it comes later.", "Pause for:"),
    "cut": ("Cut Out Frames", "These frames after the playhead are taken out. The motion flows across the cut.", "Cut out:"),
}


class LengthDialog(QDialog):
    def __init__(self, parent: Any, kind: str, frame: int, total: int, fps: int) -> None:
        super().__init__(parent)
        title, text, label = TEXTS[kind]
        self.setWindowTitle(title)
        self.setMinimumWidth(400)
        root = QVBoxLayout(self)
        root.setSpacing(10)
        root.addWidget(QLabel(text, wordWrap=True))
        row = QHBoxLayout()
        row.addWidget(QLabel(label))
        self.spin = QSpinBox(suffix=" frames", buttonSymbols=QSpinBox.ButtonSymbols.NoButtons)
        most = 3000 if kind == "length" else max(1, 3000 - total) if kind == "pause" else min(total - 2, total - frame)
        self.spin.setRange(2 if kind == "length" else 1, max(1, most))
        self.spin.setValue(total if kind == "length" else min(fps // 2, most))
        self.spin.setMinimumWidth(120)
        row.addWidget(self.spin)
        self.lbl = QLabel(objectName="Dim")
        row.addWidget(self.lbl, 1)
        root.addLayout(row)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        root.addWidget(box)

        def show(n: int) -> None:
            more = f", {round(total / n * 100)}% of the speed" if kind == "length" else ""
            self.lbl.setText(f"= {n / max(1, fps):.2f} s{more}")

        self.spin.valueChanged.connect(show)
        show(self.spin.value())
        self.spin.selectAll()

    @classmethod
    def ask(cls, parent: Any, kind: str, frame: int, total: int, fps: int) -> int:
        """The chosen number of frames, 0 when cancelled."""
        d = cls(parent, kind, frame, total, fps)
        return d.spin.value() if d.exec() else 0
