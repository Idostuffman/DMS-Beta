"""Choosing which heroes a taunt is for."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSize
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QCheckBox, QDialog, QGridLayout, QWidget, QVBoxLayout

from app.mod_widgets import button, label, open_size, row, scroll
from tools import taunt_heroes

COLUMNS = 4


class TauntHeroesDialog(QDialog):
    def __init__(self, taunt: dict[str, Any], heroes: list[dict[str, Any]], pics: dict[str, QIcon], parent: QWidget | None = None) -> None:
        """`heroes`: everybody who can be played. `result_heroes` is the choice: ids, or "all"."""
        super().__init__(parent)
        self.taunt, self.heroes = taunt, [h for h in heroes if not h.get("of")]
        self.result_heroes: list[str] | str = taunt_heroes.wanted(taunt)
        self.setWindowTitle("Choose heroes")
        self.setMinimumSize(700, 420)
        open_size(self, 760, 660)
        root = QVBoxLayout(self)
        root.addWidget(label(f"Who gets the taunt \"{taunt.get('title') or taunt.get('id')}\"?"))
        self.chk_all = QCheckBox("All heroes")
        self.chk_all.clicked.connect(self._all)
        root.addWidget(self.chk_all)
        inner = QWidget()
        grid = QGridLayout(inner)
        self.boxes: dict[str, QCheckBox] = {}
        reasons: list[str] = []
        for i, h in enumerate(sorted(self.heroes, key=lambda h: h["name"])):
            why = taunt_heroes.why_not(taunt, h["id"])
            box = QCheckBox(h["name"].replace("&", "&&"))
            if pic := pics.get(h["id"]):
                box.setIcon(pic)
                box.setIconSize(QSize(38, 46))
            box.setChecked(taunt_heroes.is_for(taunt, h["id"]))
            box.setEnabled(not why)
            box.setToolTip(why)
            box.clicked.connect(self._show)
            if why and why not in reasons:
                reasons.append(why)
            grid.addWidget(box, i // COLUMNS, i % COLUMNS)
            self.boxes[h["id"]] = box
        root.addWidget(scroll(inner), 1)
        for why in reasons:
            root.addWidget(label(why, dim=True))
        self.lbl = label("")
        root.addWidget(self.lbl)
        self.b_ok = button("Use these heroes", self._ok, primary=True)
        root.addLayout(row(self.b_ok, button("Cancel", self.reject)))
        self._show()

    def _can(self) -> list[QCheckBox]:
        return [b for b in self.boxes.values() if b.isEnabled()]

    def _all(self, on: bool) -> None:
        for b in self._can():
            b.setChecked(on)
        self._show()

    def _show(self) -> None:
        can, on = self._can(), [h for h, b in self.boxes.items() if b.isChecked()]
        self.chk_all.setEnabled(bool(can))
        self.chk_all.setChecked(bool(can) and all(b.isChecked() for b in can))
        self.b_ok.setEnabled(bool(on))
        self.lbl.setText(f"{len(on)} hero{'es' * (len(on) != 1)} chosen. The mod takes longer to build with many." if on else "Choose at least one hero.")

    def choice(self) -> list[str] | str:
        if self.chk_all.isChecked() and len(self._can()) > 1:
            return taunt_heroes.ALL

        return [*(h["id"] for h in self.heroes if self.boxes[h["id"]].isChecked()), *taunt_heroes.unknown(self.taunt, self.heroes)]

    def _ok(self) -> None:
        self.result_heroes = self.choice()
        self.accept()
