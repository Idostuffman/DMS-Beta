"""Asks who should get a hero's look, and what of it."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QCheckBox, QDialog, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout

from app import full_text
from app.mod_widgets import PATH, button, label, row


class CopyLook(QDialog):
    def __init__(self, win: Any, hero: dict[str, Any], others: list[dict[str, Any]], got: dict[str, int]) -> None:
        super().__init__(win)
        self.setWindowTitle("Copy look to another hero")
        self.setMinimumSize(440, 520)
        self.others = {h["id"]: h for h in others}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(8)
        lay.addWidget(label(f"What should the others take over from {hero['name']}?"))
        self.boxes = {}
        for k, text in (("colors", "Colours"), ("accessories", "Accessories"), ("prints", "Pictures on the clothes")):
            if got[k]:
                b = self.boxes[k] = QCheckBox(f"{text} ({got[k]})")
                b.setChecked(True)
                b.toggled.connect(lambda _on: self._check())
                lay.addWidget(b)
        if got["own"]:
            lay.addWidget(label("Your own textures, whole models and changes to single parts stay here, as they only fit this hero.", dim=True))
        self.ed = QLineEdit(placeholderText="Search", clearButtonEnabled=True)
        self.ed.textChanged.connect(lambda t: [self.list.item(i).setHidden(t.lower() not in self.list.item(i).text().lower()) for i in range(self.list.count())])
        lay.addWidget(self.ed)
        self.list = QListWidget()
        full_text.wrap(self.list)
        self.list.setIconSize(QSize(30, 36))
        for h in others:
            it = QListWidgetItem(h["name"], self.list)
            it.setData(PATH, h["id"])
            it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Unchecked)
        self.list.itemChanged.connect(lambda _it: self._check())
        lay.addWidget(self.list, 1)
        self.b_go = button("Copy", self.accept, primary=True)
        lay.addLayout(row(self.b_go, button("Cancel", self.reject)))
        self._check()

    def chosen(self) -> tuple[list[dict[str, Any]], set[str]]:
        items = [self.list.item(i) for i in range(self.list.count())]
        return [self.others[it.data(PATH)] for it in items if it.checkState() == Qt.CheckState.Checked], {k for k, b in self.boxes.items() if b.isChecked()}

    def _check(self) -> None:
        others, what = self.chosen()
        self.b_go.setEnabled(bool(others and what))
