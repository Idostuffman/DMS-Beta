"""The Mod Library: every mod in Deadlock with a picture, a switch, a word on what it changes, and what to do when two mods want the same thing."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

import mod_library as lib
import dmm
import modkit
from app import mod_core as core
from app.icons import get_icon
from app.mod_widgets import button, label, open_size, row, scroll
from app.theme import C
from modkit import ModError

KIND_ICONS = {"sounds": "speaker", "animations": "run", "effects": "sparkle", "skins": "palette", "pictures": "picture", "menus": "picture"}
CARD = f"QFrame#Card {{ background: {C['panel2']}; border: 1px solid {C['edge']}; border-radius: 4px; }}"


def size_text(n: int) -> str:
    return f"{n / 1e6:.0f} MB" if n >= 1e6 else f"{max(1, n // 1000)} KB"


def card(*widgets: Any) -> QFrame:
    f = QFrame(objectName="Card")
    f.setStyleSheet(CARD)
    lay = QHBoxLayout(f)
    lay.setContentsMargins(10, 8, 10, 8)
    lay.setSpacing(10)
    for w in widgets:
        lay.addWidget(w)
    return f


class LibraryWindow(QDialog):
    def __init__(self, win: Any) -> None:
        super().__init__(win)
        self.win = win
        self.mods: list[lib.Mod] = []
        self.clashes: list[lib.Clash] = []
        self.projects: dict[str, list[Path]] = {}
        self.words: dict[str, str] = {}
        self.boxes: dict[str, QCheckBox] = {}
        self.cards: dict[str, QFrame] = {}
        self.setWindowTitle("Mod Library")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.setMinimumSize(620, 420)
        open_size(self, 860, 720)
        self.setAcceptDrops(True)
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)
        self.lbl_top = label("")
        self.lbl_top.setStyleSheet("font-size: 12pt; font-weight: 600;")
        root.addWidget(self.lbl_top)
        self.look_only = bool(dmm.installed())
        root.addWidget(label("Every mod in Deadlock, what it changes and which one wins. Turn them on and off, sort, add and delete them in Deadlock Mod Manager." if self.look_only
                             else "Every mod in Deadlock. Tick the ones you want to play with. Changes count from the next start of the game.", dim=True))
        self.ed_find = QLineEdit(placeholderText="Search", clearButtonEnabled=True)
        self.ed_find.textChanged.connect(self._filter)
        b_add = button("Add a mod file", self._pick, "A mod you downloaded (.vpk or .zip). You can also drop it on this window.")
        b_folder = button("Open mod folder", self._open_folder, "Show the files in the file manager")
        b_add.setVisible(not self.look_only)
        root.addLayout(row(self.ed_find, b_add, b_folder, stretch=0))
        self.inner = QWidget()
        self.list = QVBoxLayout(self.inner)
        self.list.setContentsMargins(0, 0, 6, 0)
        self.list.setSpacing(6)
        root.addWidget(scroll(self.inner), 1)
        self.lbl_say = label("", dim=True)
        root.addWidget(self.lbl_say)


    def refresh(self) -> None:
        game = self.win.game

        def read() -> tuple[list[lib.Mod], list[lib.Clash], dict[str, list[Path]], dict[str, str]]:
            mods = lib.scan(game)
            clashes = lib.clashes(mods)
            return mods, clashes, modkit.project_files(), {f"{c.winner.key}|{c.loser.key}": lib.in_words(c.files, game) for c in clashes}

        def ok(out: Any) -> None:
            self.mods, self.clashes, self.projects, self.words = out
            self._fill()

        self.win.jobs.run("library", read, ok, self._error, busy="Reading your mods")

    def _error(self, exc: BaseException) -> None:
        core.show_error(self, exc)

    def say(self, text: str) -> None:
        self.lbl_say.setText(text)


    def _fill(self) -> None:
        while self.list.count():
            it = self.list.takeAt(0)
            if w := it.widget():
                w.hide()
                w.deleteLater()
        self.boxes, self.cards = {}, {}
        on = [m for m in self.mods if m.on]
        self.lbl_top.setText(f"{len(on)} of {len(self.mods)} mods are on" if self.mods else "No mods in Deadlock yet")
        if not modkit.addons_enabled(self.win.game):
            self.list.addWidget(self._note("Deadlock does not load mods yet. Start Deadlock Mod Manager once, it turns that on."))
        for c in self.clashes:
            self.list.addWidget(self._clash(c))
        for m in self.mods:
            self.cards[m.key] = w = self._card(m)
            self.list.addWidget(w)
        self.list.addStretch(1)
        self._filter()

    def _note(self, text: str) -> QFrame:
        t = label(text)
        t.setStyleSheet(f"color: {C['accent']}; font-weight: 600;")
        return card(t)

    def _clash(self, c: lib.Clash) -> QFrame:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        what = self.words.get(f"{c.winner.key}|{c.loser.key}", "")
        t = label(f"Two mods change the same thing: {what}")
        t.setStyleSheet(f"color: {C['accent']}; font-weight: 600;")
        lay.addWidget(t)
        lay.addWidget(label(f"You see \"{c.winner.name}\" now. \"{c.loser.name}\" loses there ({len(c.files)} file{'s' * (len(c.files) != 1)})."))
        b = button(f"Show \"{c.loser.name}\" instead".replace("&", "&&"), lambda: self._do(lambda g: lib.let_win(g, c.loser, c.winner, self.mods), f"\"{c.loser.name}\" wins now."),
                   "It goes in front of every mod that changes the same things. Deadlock takes the mod with the lower number.")
        if self.look_only:
            lay.addWidget(label(f"To see \"{c.loser.name}\" instead, move it above the other one in Deadlock Mod Manager, or turn the other one off there.", dim=True))
        else:
            lay.addLayout(row(b))
        f = card(w)
        f.setProperty("names", f"{c.winner.name} {c.loser.name}")
        return f

    def _picture(self, m: lib.Mod) -> QLabel:
        pic = QLabel()
        icon = next((self.win.pics[h] for h in m.heroes if h in self.win.pics), None)
        if icon:
            pic.setPixmap(icon.pixmap(QSize(38, 46)))
        else:
            pic.setPixmap(get_icon(KIND_ICONS.get(m.kinds[0] if m.kinds else "", "cube"), C["dim"]).pixmap(QSize(32, 32)))
        pic.setFixedSize(44, 50)
        pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        return pic

    def about(self, m: lib.Mod) -> str:
        """What a mod does, in a line."""
        game = self.win.game
        if m.broken:
            return m.broken
        names = [game.hero(h)["name"] for h in m.heroes]
        who = ", ".join(names[:4]) + (f" and {len(names) - 4} more" if len(names) > 4 else "")
        text = ", ".join(m.kinds[:4])
        return f"{who + ': ' if who else ''}{text[:1].lower() if who else text[:1].upper()}{text[1:]}"

    def trouble(self, m: lib.Mod) -> str:
        """What an update of the game did to it."""
        if m.mine:
            return "Made for an earlier version of Deadlock. Renew it, an old one can crash the game." if m.on and m.ours.get("old") else ""
        if m.on and m.ours and m.ours.get("old"):
            return "Made for an earlier version of Deadlock. Look for a newer version from its author, or turn it off. An old one can crash the game."
        if m.changed:
            return f"Deadlock's update changed {len(m.changed)} of the things this mod replaces. If something looks wrong or the game crashes, turn it off and look for a newer version of it."
        if m.on and m.gone and len(m.gone) >= len(m.files) / 2:
            return "Deadlock no longer has most of what this mod replaces, so it probably does nothing. Look for a newer version of it."
        return ""

    def _card(self, m: lib.Mod) -> QFrame:
        box = QCheckBox("On" if m.on else "Off")
        box.setChecked(m.on)
        box.setEnabled(not self.look_only and (not m.broken or m.on))
        box.setMinimumWidth(48)
        box.setAccessibleName(f"{m.name} on or off")
        box.clicked.connect(lambda on: self._switch(m, on))
        self.boxes[m.key] = box
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        name = label(m.name)
        name.setTextFormat(Qt.TextFormat.PlainText)
        name.setStyleSheet("font-weight: 600; font-size: 10.5pt;" + ("" if m.on else f" color: {C['dim']};"))
        lay.addWidget(name)
        lay.addWidget(label(self.about(m)))
        lay.addWidget(label(f"{'Made here. ' if m.mine else f'By {who}. ' if (who := (m.ours or {}).get('author')) else ''}{size_text(m.size)}, {m.key}", dim=True))
        if t := self.trouble(m):
            warn = label(t)
            warn.setStyleSheet(f"color: {C['accent']};")
            lay.addWidget(warn)
        side = QWidget()
        col = QVBoxLayout(side)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(4)
        if m.mine and m.ours.get("project") in self.projects:
            if self.trouble(m):
                col.addWidget(button("Renew", lambda: self._renew(m), "Checks every change against the new Deadlock and makes the mod anew", primary=True))
            col.addWidget(button("Open project", lambda: self._open(m), "Go on working on it"))
        if not self.look_only:
            col.addWidget(button("Delete", lambda: self._delete(m), "Move the mod's file to the recycle bin"))
        col.addStretch(1)
        f = card(box, self._picture(m), w, side)
        f.layout().setStretch(2, 1)
        f.setProperty("names", f"{m.name} {self.about(m)} {m.key}")
        return f

    def _filter(self) -> None:
        w = self.ed_find.text().lower().strip()
        for i in range(self.list.count()):
            if f := self.list.itemAt(i).widget():
                f.setVisible(w in str(f.property("names") or "").lower())


    def _do(self, fn: Any, done: str) -> None:
        """Change something in the mod folder, then read it again."""
        game = self.win.game

        def ok(_r: Any) -> None:
            self.say(done)
            self.refresh()
            self.win._check_installed()

        def fail(exc: BaseException) -> None:
            self._error(exc)
            self.refresh()

        self.win.jobs.run("library change", lambda: fn(game), ok, fail, busy="Changing your mods")

    def _switch(self, m: lib.Mod, on: bool) -> None:
        self._do(lambda g: lib.switch(g, m, on), f"\"{m.name}\" is {'on' if on else 'off'} now.")

    def _delete(self, m: lib.Mod) -> None:
        more = "\n\nYour project stays, you can build it again." if m.mine and m.ours.get("project") in self.projects else ""
        if core.ask(self, "Delete this mod?", f"\"{m.name}\" goes to the recycle bin ({size_text(m.size)}). To only leave it out for a while, turn it off instead.{more}", [("go", "Move to the recycle bin")]) != "go":
            return

        def work(g: Any) -> None:
            lib.ready()
            modkit._take_out(g, m.file)
        self._do(work, f"\"{m.name}\" is in the recycle bin.")

    def _open(self, m: lib.Mod) -> None:
        if self._load(m):
            self.close()
            self.win.raise_()

    def _load(self, m: lib.Mod) -> bool:
        """Open the project of an installed mod, in the version that is installed. False when the user stays with the open one."""
        files = self.projects[m.ours["project"]]
        pick = str(files[0]) if len(files) == 1 else core.ask(self, "Which project?", f"Several projects belong to \"{m.name}\". They are copies of each other. Which one do you want to open?", [(str(f), f.stem) for f in files])
        if not pick:
            return False
        self.win.load(Path(pick))
        st = self.win.studio
        if st.project["id"] != m.ours["project"]:
            return False
        if len(st.versions) > 1:
            vid = next((v["id"] for v in st.versions if v["id"] == m.ours.get("version_of")), "") \
                or next((v["id"] for v in st.versions if f"{st.project['name']} - {v['name']}" == m.ours.get("name")), "") \
                or core.ask(self, "Which version is it?", f"\"{m.name}\" is in Deadlock, but no version of this mod has that name now. Which one do you want?", [(v["id"], v["name"]) for v in st.versions])
            if not vid:
                return False
            st.open_version(vid)
        return True

    def _renew(self, m: lib.Mod) -> None:
        if not self._load(m):
            return
        self.close()
        self.win.repair(then_install=True)

    def _open_folder(self) -> None:
        d = lib.folder(self.win.game)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(d if d.is_dir() else d.parent)))

    def _pick(self) -> None:
        if f := core.pick_file(self, "Add a mod to Deadlock", "Mods (*.vpk *.zip)"):
            self.add(f)

    def add(self, file: str) -> None:
        dmm.hands_off()
        src = Path(file)
        if src.suffix.lower() == ".zip":
            def found(inside: list[str]) -> None:
                if not inside:
                    raise ModError(f"There is no mod in {src.name}: it holds no .vpk file.")
                one = inside[0] if len(inside) == 1 else core.ask(self, "Which one?", f"{src.name} holds several mod files.", [(n, n) for n in inside[:12]])
                if one:
                    self._do(lambda g: lib.add(g, modkit.out_of_zip(src, one)), f"{src.name} is in Deadlock now.")

            self.win.jobs.run("library zip", lambda: modkit.mods_in_zip(src), found, self._error, busy="Reading the zip")
            return
        if src.suffix.lower() != ".vpk":
            raise ModError(f"{src.name} is not a mod file. Those end in .vpk, or it is a zip with one in it.")
        self._do(lambda g: lib.add(g, Path(file)), f"{Path(file).name} is in Deadlock now.")

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if any(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        files = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        event.acceptProposedAction()
        QTimer.singleShot(0, lambda: self.add(files[0]))
        if len(files) > 1:
            self.say("One file at a time: only the first one was used.")

