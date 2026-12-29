"""Everything a mod needs for a mod site, in one place."""

from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Any

from PySide6.QtCore import QSize
from PySide6.QtGui import QIcon, QImage
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QVBoxLayout, QWidget

import modkit
import publish
from app import mod_core as core
from app.mod_widgets import PATH, button, label, open_size, row, thumb


class PublishWindow(QDialog):
    def __init__(self, win: Any) -> None:
        super().__init__(win)
        self.win, self.project = win, win.studio.project
        self.info = self.project.get("publish") or {}
        self.setWindowTitle("Ready for a mod site")
        self.setMinimumSize(720, 520)
        open_size(self, 900, 680)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(8)
        root.addWidget(label("Fill this in once. You get a folder with the mod, the cover, the pictures and the text, to upload to a site such as GameBanana.", dim=True))
        body = QHBoxLayout()
        body.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(5)
        self.ed_name = QLineEdit(self.project["name"], maxLength=60)
        self.ed_author = QLineEdit(self.project.get("author") or "", placeholderText="Shown in the mod and its README", maxLength=60)
        self.ed_version = QLineEdit(self.info.get("version") or "1.0", maxLength=12)
        for text, w in (("Name of the mod", self.ed_name), ("Your name", self.ed_author), ("Version", self.ed_version)):
            left.addWidget(label(text))
            left.addWidget(w)
        left.addWidget(label("Description"))
        self.ed_text = QPlainTextEdit(self.info.get("text") or "")
        self.ed_text.setPlaceholderText("What does your mod do?")
        self.ed_text.setTabChangesFocus(True)
        left.addWidget(self.ed_text, 1)
        left.addLayout(row(button("List what the mod changes", self._draft, "Writes the beginning for you")))
        left.addWidget(label("Credits"))
        self.ed_credits = QPlainTextEdit(self.info.get("credits") or "")
        self.ed_credits.setPlaceholderText("Whose models, pictures or sounds did you use?")
        self.ed_credits.setTabChangesFocus(True)
        self.ed_credits.setFixedHeight(64)
        left.addWidget(self.ed_credits)
        body.addLayout(left, 3)

        side = QWidget()
        right = QVBoxLayout(side)
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(5)
        right.addWidget(label("Pictures. The first one is the cover."))
        self.pics = QListWidget()
        self.pics.setIconSize(QSize(224, 126))
        self.pics.setMinimumHeight(180)
        right.addWidget(self.pics, 1)
        right.addLayout(row(button("Take a photo", self._photo, "Open the photo studio"), button("Add a picture", self._add)))
        self.b_cover, self.b_remove = button("Make it the cover", self._cover), button("Remove", self._remove)
        right.addLayout(row(self.b_cover, self.b_remove))
        self.lbl_others = label("")
        right.addWidget(self.lbl_others)
        body.addWidget(side, 2)
        root.addLayout(body, 1)
        self.lbl = label("")
        root.addWidget(self.lbl)
        root.addLayout(row(button("Make the package", self.make, primary=True), button("Close", self.accept)))

        self.pics.itemSelectionChanged.connect(self._buttons)
        for e in (self.ed_name, self.ed_author, self.ed_version, self.ed_text, self.ed_credits):
            e.textChanged.connect(self._hint)
        others = publish.others_work(self.project)
        self.lbl_others.setText("\n".join(others))
        self.lbl_others.setVisible(bool(others))
        self.fill()


    def _files(self) -> list[str]:
        return self.info.setdefault("pictures", [])

    def fill(self, at: int = 0) -> None:
        self.info = {**(self.project.get("publish") or {}), **{k: v for k, v in self.info.items() if k != "pictures"}}
        self.info["pictures"] = list(self.info.get("pictures") or [])
        self.pics.clear()
        for i, f in enumerate(list(self._files())):
            im = QImage(str(modkit.import_path(f)))
            it = QListWidgetItem(QIcon(thumb(im, 224, 126)), "Cover" if i == 0 else f"Picture {i + 1}", self.pics)
            it.setData(PATH, f)
            if im.isNull():
                it.setText("This picture is gone. Remove it.")
        if self.pics.count():
            self.pics.setCurrentRow(min(at, self.pics.count() - 1))
        self._buttons()
        self._hint()

    def _buttons(self) -> None:
        i = self.pics.currentRow()
        self.b_cover.setEnabled(i > 0)
        self.b_remove.setEnabled(i >= 0)

    def _add(self) -> None:
        if f := core.pick_file(self, "Pick a picture", "Pictures (*.png *.jpg *.jpeg *.webp *.bmp)"):
            modkit.open_picture(Path(f))
            kept = modkit.keep_import(f)
            if kept not in self._files():
                self._files().append(kept)
            self._store()
            self.fill(len(self._files()))

    def _cover(self) -> None:
        f = self._files().pop(self.pics.currentRow())
        self._files().insert(0, f)
        self._store()
        self.fill()

    def _remove(self) -> None:
        i = self.pics.currentRow()
        self._files().pop(i)
        self._store()
        self.fill(i)

    def _photo(self) -> None:
        self._store()
        w = self.win.open_photos(self)
        w.finished.connect(lambda _r: self.fill())


    def _draft(self) -> None:
        text = publish.draft({**self.project, "name": self.ed_name.text().strip() or self.project["name"]}, {h["id"]: h["name"] for h in self.win.game.playable()})
        old = self.ed_text.toPlainText().strip()
        self.ed_text.setPlainText(f"{old}\n\n{text}" if old and text not in old else text)

    def _hint(self) -> None:
        got = {**self.project, "author": self.ed_author.text(), "publish": {**self.info, "text": self.ed_text.toPlainText()}}
        gone = publish.missing(got)
        self.lbl.setText(f"Most sites also want {modkit.in_words(gone)}." if gone else "Everything is there.")

    def _store(self) -> None:
        self.info = {**self.info, "version": self.ed_version.text().strip() or "1.0", "text": self.ed_text.toPlainText().strip(), "credits": self.ed_credits.toPlainText().strip()}
        author, name = self.ed_author.text().strip(), self.ed_name.text().strip()
        if self.project.get("publish") != self.info or self.project.get("author", "") != author:
            self.project["publish"], self.project["author"] = copy.deepcopy(self.info), author
            self.win.studio.touch()
        if name and name != self.project["name"]:
            self.win.rename(name)

    def make(self) -> None:
        self._store()
        folder = core.pick_folder(self, "Where should the folder with everything go?")
        if folder and self.win.build_package(Path(folder)):
            out = Path(folder) / publish.folder_name(self.project)
            self.lbl.setText(f"Done: {out}")
            os.startfile(out)
        elif folder:
            self.lbl.setText("The package was not made. Press \"Make the package\" to try again.")

    def done(self, r: int) -> None:
        self._store()
        super().done(r)
