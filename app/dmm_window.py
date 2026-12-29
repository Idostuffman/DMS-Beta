"""Handing a finished mod to Deadlock Mod Manager: the check, the steps, the words to copy, and a folder with several mods."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QDialog, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QVBoxLayout, QWidget

import dmm
import hud
import modkit
import publish
from app import mod_core as core
from app.mod_widgets import PATH, button, label, open_size, row, scroll
from app.mod_library import card
from app.theme import C
from modkit import ModError

LOOK = {"ok": ("✓", "#4cc27a"), "fix": ("✗", "#e85858"), "note": ("!", C["accent"]), "open": ("?", C["dim"])}


def show_file(f: Path) -> None:
    subprocess.Popen(f'explorer /select,"{f}"')


def words(project: dict[str, Any], game: modkit.Game) -> dict[str, str]:
    """What DMM and the mod sites ask for."""
    heroes = {h["id"]: h["name"] for h in game.playable()}
    text = ((project.get("publish") or {}).get("text") or "").strip() or publish.draft(project, heroes)
    return {"Name": project["name"], "Author": project.get("author") or "", "Category": dmm.category(project), "Description": text}


class HandOver(QDialog):
    def __init__(self, win: Any, project: dict[str, Any], archive: Path, points: list[dmm.Point]) -> None:
        super().__init__(win)
        self.win, self.archive, self.points = win, archive, points
        good = dmm.ready(points)
        self.setWindowTitle("Ready for Deadlock Mod Manager" if good else "Not ready for Deadlock Mod Manager yet")
        self.setMinimumSize(760, 520)
        open_size(self, 940, 760)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(8)
        self.lbl = label("Your mod is ready for Deadlock Mod Manager." if good else "Your mod was built, but fix the red points first.")
        self.lbl.setStyleSheet(f"font-weight: 700; font-size: 11pt; color: {LOOK['ok' if good else 'fix'][1]};")
        root.addWidget(self.lbl)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 6, 0)
        lay.setSpacing(8)

        checks = QWidget()
        col = QVBoxLayout(checks)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(4)
        for p in sorted(points, key=lambda p: ("fix", "note", "ok", "open").index(p.state)):
            sign, color = LOOK[p.state]
            t = label(f"{sign}   {p.text}" + (f"\n      {p.fix}" if p.fix else ""))
            t.setTextFormat(Qt.TextFormat.PlainText)
            t.setStyleSheet(f"color: {color};")
            if len(p.files) > 3:
                t.setToolTip("\n".join(p.files[:40]))
            col.addWidget(t)
        lay.addWidget(card(checks))

        steps = QWidget()
        col = QVBoxLayout(steps)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(5)
        here = dmm.installed()
        self.steps = label(f"1.   Open Deadlock Mod Manager and go to {dmm.ADD}.\n2.   Choose the file {archive.name}. \"Show the file\" opens its folder.\n"
                           "3.   Copy the words below into its fields, then turn the mod on. It may ask which version you want under Manage Files.\n4.   Start Deadlock from there.")
        col.addWidget(self.steps)
        b = button("Show the file", lambda: show_file(archive), "Opens its folder with the file selected", primary=True)
        b2 = button("Open Deadlock Mod Manager", self._open_dmm)
        b2.setVisible(bool(here))
        col.addLayout(row(b, b2, button("Copy its place", lambda: self._copy(str(archive), "The place of the file"))))
        if hud.project_fonts(project):
            col.addWidget(label("Custom fonts in this mod were installed into Deadlock on this PC automatically. Share your mod as a zip to bundle the fonts folder and install steps for others.", dim=True))
        col.addWidget(label("Is an older version of this mod in Deadlock Mod Manager already? Open the mod's page there and use \"Replace a local mod's VPKs\". The names in the zip stay the same as long as you don't rename the mod or its versions.", dim=True))
        lay.addWidget(card(steps))

        said = QWidget()
        col = QVBoxLayout(said)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(4)
        self.fields: dict[str, Any] = {}
        for name, text in words(project, win.game).items():
            col.addWidget(label(name + (". Its lists have names of their own, so look for the closest one" if name == "Category" else "")))
            if name == "Description":
                w = QPlainTextEdit(text)
                w.setReadOnly(True)
                w.setMinimumHeight(110)
            else:
                w = QLineEdit(text, readOnly=True, placeholderText="Fill it in under Share, A mod site" if name == "Author" else "")
            self.fields[name] = w
            col.addLayout(row(w, button("Copy", lambda _=False, n=name: self._copy(words_of(self.fields[n]), n)), stretch=0))
        lay.addWidget(card(said))
        lay.addWidget(label("One-click install and messages about new versions only work for mods that are on GameBanana. A mod added as a file never gets them. "
                            f"If other people's work is in your mod, ask them first and name them. {dmm.RISK}", dim=True))
        lay.addStretch(1)
        root.addWidget(scroll(inner), 1)
        self.said = label("", dim=True)
        root.addWidget(self.said)
        root.addLayout(row(button("Several mods at once", self._several, "A folder with some or all of your mods, which Deadlock Mod Manager reads in one go"), button("Close", self.accept)))

    def _copy(self, text: str, what: str) -> None:
        QGuiApplication.clipboard().setText(text)
        self.said.setText(f"{what} is copied." if text else f"{what} is empty.")

    def _open_dmm(self) -> None:
        exe = dmm.installed()
        if not exe:
            raise ModError("Deadlock Mod Manager was not found any more.")
        try:
            subprocess.Popen([str(exe)], cwd=str(exe.parent), close_fds=True)
        except OSError as exc:
            raise ModError(f"Deadlock Mod Manager could not be started.\n({exc})") from None

    def _several(self) -> None:
        d = Several(self.win, self)
        if d.exec() and d.chosen():
            self.win.build_folder(d.chosen())


def words_of(w: Any) -> str:
    return w.toPlainText() if isinstance(w, QPlainTextEdit) else w.text()


class Several(QDialog):
    """Which mods go into the folder."""

    def __init__(self, win: Any, parent: Any = None) -> None:
        super().__init__(parent or win)
        self.setWindowTitle("Several mods at once")
        self.setMinimumSize(460, 420)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(8)
        root.addWidget(label("Tick the mods. They are all built and put into one folder with a list."))
        self.list = QListWidget()
        now = str(win.studio.path)
        for files in modkit.project_files().values():
            for f in files:
                it = QListWidgetItem(f.stem, self.list)
                it.setData(PATH, str(f))
                it.setCheckState(Qt.CheckState.Checked if str(f) == now else Qt.CheckState.Unchecked)
        self.list.sortItems()
        self.list.itemChanged.connect(lambda _i: self._count())
        root.addWidget(self.list, 1)
        self.b_go = button("Choose the folder", self.accept, primary=True)
        root.addLayout(row(self.b_go, button("Cancel", self.reject)))
        self._count()

    def chosen(self) -> list[Path]:
        return [Path(it.data(PATH)) for i in range(self.list.count()) if (it := self.list.item(i)).checkState() == Qt.CheckState.Checked]

    def _count(self) -> None:
        self.b_go.setEnabled(bool(self.chosen()))


def tell_folder(win: Any, folder: Path) -> None:
    core.tell(win, "The folder is ready", f"{folder}\n\nIn Deadlock Mod Manager use \"{dmm.IMPORT}\" and choose this folder. Other managers that read {dmm.MANIFEST} take it too.")
