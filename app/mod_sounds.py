"""The Sounds page: every sound of the game in one menu, to hear, replace, add to or mute. Footsteps are locked."""

from __future__ import annotations

import copy
import re
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from PySide6.QtCore import QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import QAbstractItemView, QCheckBox, QComboBox, QHeaderView, QLineEdit, QMenu, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

import modkit
import sound_catalog
from app import full_text
from app import mod_core as core
from app.icons import get_icon
from app.mod_audio import Wave, import_audio, matching_volume, measure
from app.mod_pages import Page
from app.mod_widgets import PATH, Percent, button, label, row
from app.theme import C
from modkit import ModError

FILE = Qt.ItemDataRole.UserRole + 1
GROUP = FILE + 1
LIMIT = 1500
MEASURED = 24
EVERYTHING = "*"
MINE = "+"


def _by_name(file: str) -> list[Any]:
    """Line 2 comes before line 10."""
    return [int(x) if i % 2 else x for i, x in enumerate(re.split(r"(\d+)", Path(file).name.lower()))]


class SoundTree(QTreeWidget):
    """Groups, sounds, and the variations of a sound. Audio files can be dropped on a line."""

    dropped = Signal(object, list)
    play = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.before: list[QTreeWidgetItem] = []
        self.setColumnCount(2)
        self.setHeaderHidden(True)
        self.header().setStretchLastSection(False)
        self.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.header().setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self.setColumnWidth(1, 88)
        full_text.wrap(self)
        self.setIconSize(QSize(14, 14))
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.play.emit()
        else:
            super().keyPressEvent(event)

    @staticmethod
    def _audio(event: Any) -> list[str]:
        return [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile() and Path(u.toLocalFile()).suffix.lower() in core.AUDIO_EXT]

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        self.before = self.selectedItems()
        event.acceptProposedAction() if self._audio(event) else event.ignore()

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        it = self.itemAt(event.position().toPoint())
        ok = bool(it and it.data(0, PATH) and self._audio(event))
        if ok:
            self.setCurrentItem(it)
        event.acceptProposedAction() if ok else event.ignore()

    def dropEvent(self, event) -> None:  # noqa: N802
        it, files = self.itemAt(event.position().toPoint()), self._audio(event)
        event.acceptProposedAction()
        if it and it.data(0, PATH) and files:
            if len(self.before) > 1 and it in self.before:
                self.clearSelection()
                for x in self.before:
                    x.setSelected(True)
            key = (it.data(0, PATH), it.data(0, FILE) or "")
            QTimer.singleShot(0, lambda: self.dropped.emit(key, files))


class SoundsPage(Page):
    TITLE = "Sounds"
    TEXT = "Every sound of the game. Pick one to hear it, then drop your own file on it or press Replace."

    def build(self) -> None:
        self.cat: sound_catalog.Catalog | None = None
        self.player: Any = None
        self.tmp: tempfile.TemporaryDirectory | None = None
        self.turn = 0
        self.want = ""
        self.own = 0
        self.waiting = ("", "")
        self.stamps: dict[tuple[str, str], int] = {}
        self.jobs_started = 0
        self.filling = False
        self.plain = True
        self.cmb = QComboBox()
        self.cmb.setMaxVisibleItems(20)
        self.cmb.addItem("This hero", "")
        for key, name in sound_catalog.AREAS:
            self.cmb.addItem(name, key)
        self.cmb.insertSeparator(1)
        self.cmb.addItem("Everything in the game", EVERYTHING)
        self.cmb.addItem("Only what I changed", MINE)
        self.cmb.currentIndexChanged.connect(lambda _i: self._fill())
        self.search = QLineEdit(placeholderText="Search a sound, ability, item or spoken line", clearButtonEnabled=True)
        t = QTimer(self.search, singleShot=True, interval=200)
        t.timeout.connect(self._fill)
        self.search.textChanged.connect(lambda _t: t.start())
        self.lay.addWidget(self.cmb)
        self.lay.addWidget(self.search)
        self.lbl_count = label(dim=True)
        self.chk_auto = QCheckBox("Play on click")
        self.chk_auto.setChecked(True)
        self.lay.addLayout(row(self.lbl_count, self.chk_auto, stretch=0))
        self.tree = SoundTree()
        self.tree.setMinimumHeight(150)
        self.tree.itemSelectionChanged.connect(self._picked)
        self.tree.itemDoubleClicked.connect(lambda it, _c: it.data(0, PATH) and self._play_original())
        self.tree.play.connect(self._play_original)
        self.tree.dropped.connect(self._dropped)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.lay.addWidget(self.tree, 1)

        self.lbl = label()
        self.lbl.setTextFormat(Qt.TextFormat.RichText)
        self.lay.addWidget(self.lbl)
        self.b_old = button(" Original", self._play_original, "Space plays it too. Press again for the next variation.")
        self.b_new = button(" Mine", self._play_new, "Hear your own sound the way it will be in the game")
        self.b_stop = button(" Stop", self.stop)
        for b, icon in ((self.b_old, "play"), (self.b_new, "play"), (self.b_stop, "stop")):
            b.setIcon(get_icon(icon, C["text"]))
        self.lay.addLayout(row(self.b_old, self.b_new, self.b_stop))
        self.b_replace = button("Replace", self._replace, "Use your own file (such as WAV, MP3, OGG, FLAC or M4A). Several files take turns at random.", primary=True)
        self.b_add = button("Add extra", self._add, "Keep what is there and add your own as one more random variation")
        self.b_mute = button("Mute", self._mute, "Make this sound silent")
        self.b_undo = button("Reset", self._undo, "Go back to the game's sound")
        for b in (self.b_add, self.b_mute, self.b_undo):
            b.setMinimumHeight(34)
        self.lay.addLayout(row(self.b_replace, self.b_add, self.b_mute, self.b_undo, stretch=0))
        self.b_export_pack = button("Export pack...", self._export_pack, "Save all unlocked sounds in this category to a folder")
        self.b_import_pack = button("Import pack...", self._import_pack, "Replace matching sounds in this category from a folder")
        self.lay.addLayout(row(self.b_export_pack, self.b_import_pack))

        self.box = QWidget()
        col = QVBoxLayout(self.box)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(6)
        self.cmb_own = QComboBox()
        self.cmb_own.activated.connect(self._pick_own)
        self.b_drop = button("Remove", self._remove_own, "Take this one out again")
        col.addLayout(row(self.cmb_own, self.b_drop, stretch=0))
        self.wave = Wave()
        self.wave.trimmed.connect(lambda a, b: self._change(start=a, end=b))
        col.addWidget(self.wave)
        self.sl_volume = Percent("Volume", 0, 3, 1)
        self.sl_volume.value_changed.connect(self.wave.set_volume)
        self.sl_volume.edit_finished.connect(lambda: self._change(volume=round(self.sl_volume.value(), 2)))
        col.addWidget(self.sl_volume)
        self.sl_pitch = Percent("Pitch", -12, 12, 0, " st", 0)
        self.sl_pitch.edit_finished.connect(lambda: self._change(pitch=round(self.sl_pitch.value(), 1)))
        col.addWidget(self.sl_pitch)
        self.chk_radio = QCheckBox("Radio filter")
        self.chk_radio.setToolTip("Apply a 300-3400 Hz radio bandpass and warm saturation")
        self.chk_radio.clicked.connect(lambda on: self._change(radio=on))
        self.chk_norm = QCheckBox("Normalize")
        self.chk_norm.setToolTip("Scale peak level to -1 dBFS")
        self.chk_norm.clicked.connect(lambda on: self._change(normalize=on))
        self.chk_fade = QCheckBox("Soft fade")
        self.chk_fade.setToolTip("Apply smooth 0.15 s fade-in and fade-out")
        self.chk_fade.clicked.connect(lambda on: self._change(fade_in=0.15 if on else 0.0, fade_out=0.15 if on else 0.0))
        col.addLayout(row(self.chk_radio, self.chk_norm, self.chk_fade, stretch=0))
        self.b_match = button("As loud as the original", self._match)
        self.chk_loop = QCheckBox("Repeat without a gap")
        self.chk_loop.setToolTip("For sounds that keep going, such as a hum or music")
        self.chk_loop.clicked.connect(lambda on: self._change(loop=on))
        col.addLayout(row(self.b_match, label(), self.chk_loop, stretch=1))
        self.lay.addWidget(self.box)
        self._refresh()


    def set_hero(self, hero: dict[str, Any]) -> None:
        self.cmb.setItemText(0, hero["name"])
        self.cmb.setItemData(0, hero.get("of", hero["id"]))
        if not self.cat and self.isVisible():
            self._load()
        elif self.cat and self.cmb.currentIndex() == 0:
            self._fill()

    def on_show(self) -> None:
        self._load()

    def _load(self) -> None:
        if self.cat:
            return
        if not self.win.game:
            self.lbl_count.setText("Waiting for Deadlock to be read")
            return
        game = self.win.game

        def ok(cat: sound_catalog.Catalog) -> None:
            self.cat = cat
            self._fill()

        self.lbl_count.setText("Reading the sounds of the game. This takes a moment the first time.")
        self.win.jobs.run("sounds", game.sounds, ok, busy="Reading the sounds")

    def _changed(self) -> list[sound_catalog.Row]:
        """Sounds with a change, in the order of the list."""
        keys: dict[str, sound_catalog.Row] = {}
        for e in self.win.studio.edits:
            if e["type"] == "soundevent" and (r := self.cat.index.get(e["path"])):
                keys[r.key] = r
            elif e["type"] == "sound":
                for r in self.cat.of_file.get(e["path"], [])[:1]:
                    keys[r.key] = r
        return list(keys.values())

    def _fill(self) -> None:
        if not self.cat or not self.cmb.itemData(0):
            return
        area, words = self.cmb.currentData(), self.search.text().strip()
        if area == MINE:
            parts = words.lower().split()
            rows = [r for r in self._changed() if all(p in r.find for p in parts)]
        elif area == EVERYTHING:
            rows = self.cat.search(words) if words else []
        else:
            rows = self.cat.search(words, area)
        n = len(rows)
        shown = rows if area not in (EVERYTHING,) else rows[:LIMIT]
        wide = area in (EVERYTHING, MINE)
        names = {**dict(sound_catalog.AREAS), **{h["id"]: h["name"] for h in self.win.game.heroes()}}
        old = [(it.data(0, PATH), it.data(0, FILE)) for it in self.tree.selectedItems()]
        tops = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        unfolded = {g.data(0, GROUP) for g in tops if g.isExpanded()} if self.plain else set()
        self.plain = not words and area != MINE
        self.filling = True
        self.tree.setUpdatesEnabled(False)
        self.tree.clear()
        groups: dict[tuple[str, str], QTreeWidgetItem] = {}
        for r in shown:
            key = (r.area, r.group)
            if key not in groups:
                g = groups[key] = QTreeWidgetItem([f"{names.get(r.area, '')}: {r.group}" if wide else r.group, ""])
                font = g.font(0)
                font.setBold(True)
                g.setFont(0, font)
                g.setFlags(Qt.ItemFlag.ItemIsEnabled)
                g.setData(0, GROUP, r.group)
            it = QTreeWidgetItem(groups[key], [f"“{r.text}”\n{r.name}" if r.text else r.name, ""])
            it.setData(0, PATH, r.key)
            it.setToolTip(0, r.text or r.event or r.key)
            if len(r.files) > 1:
                for i, f in enumerate(r.files):
                    sub = QTreeWidgetItem(it, [f"Variation {i + 1}   {core.nice(Path(f).name.split('.')[0])}", ""])
                    sub.setData(0, PATH, r.key)
                    sub.setData(0, FILE, f)
                    sub.setToolTip(0, f)
        self.tree.addTopLevelItems(list(groups.values()))
        for g in groups.values():
            g.setText(1, f"{g.childCount():,}")
            g.setExpanded(bool(words) and n <= 300 or area == MINE or len(groups) == 1 or g.data(0, GROUP) in unfolded)
        self.tree.setUpdatesEnabled(True)
        self.filling = False
        self._marks()
        if area == EVERYTHING and not words:
            self.lbl_count.setText(f"Type above to search all {len(self.cat.rows):,} sounds of the game.")
        elif area == MINE and not n:
            self.lbl_count.setText("You haven't changed any sound yet." if not words else "Nothing found among your changes.")
        elif not n:
            self.lbl_count.setText("Nothing found here. Pick \"Everything in the game\" above to search everywhere.")
        else:
            self.lbl_count.setText(f"{n:,} sounds" + (f", showing the first {LIMIT:,}. Type more to narrow it down." if n > len(shown) else ""))
        want, self.want = self.want, ""
        if want:
            self._show(want, "")
        else:
            for key, file in old[:200]:
                if it := self._item(key, file or ""):
                    self.tree.blockSignals(True)
                    it.setSelected(True)
                    self.tree.blockSignals(False)
                    self._unfold(it)
        self._refresh()

    def _items(self) -> list[QTreeWidgetItem]:
        out = []
        for i in range(self.tree.topLevelItemCount()):
            g = self.tree.topLevelItem(i)
            for j in range(g.childCount()):
                out.append(g.child(j))
        return out

    def _item(self, key: str, file: str = "") -> QTreeWidgetItem | None:
        it = next((x for x in self._items() if x.data(0, PATH) == key), None)
        if it and file:
            return next((it.child(i) for i in range(it.childCount()) if it.child(i).data(0, FILE) == file), it)
        return it

    def _marks(self) -> None:
        if not self.cat:
            return
        events = {e["path"]: e for e in self.win.studio.edits if e["type"] == "soundevent"}
        files = {e["path"]: e for e in self.win.studio.edits if e["type"] == "sound"}
        colour = {True: QColor(C["accent"]), False: QColor(C["text"])}
        for it in self._items():
            r = self.cat.index[it.data(0, PATH)]
            n = sum(f in files for f in r.files)
            e = events.get(r.key) or (files.get(r.files[0]) if len(r.files) == 1 else None)
            note = (core.edit_detail(e) if e else f"{n} of {len(r.files)} changed" if n else "locked" if r.locked
                    else f"{len(r.files)} variations" if len(r.files) > 1 else "" if r.files else "silent")
            self._paint(it, note, bool(e or n), r.locked, colour)
            for i in range(it.childCount()):
                f = it.child(i).data(0, FILE)
                e = files.get(f)
                self._paint(it.child(i), core.edit_detail(e) if e else "locked" if self.cat.is_step(f) else "", bool(e), self.cat.is_step(f), colour)

    @staticmethod
    def _paint(it: QTreeWidgetItem, note: str, changed: bool, locked: bool, colour: dict[bool, QColor]) -> None:
        it.setText(1, note)
        it.setIcon(1, get_icon("lock", C["dim"]) if locked else QIcon())
        it.setToolTip(1, sound_catalog.FOOTSTEP_TEXT if locked else note)
        it.setForeground(0, QColor(C["faint"]) if locked else colour[changed])
        it.setForeground(1, QColor(C["accent"] if changed else C["dim"]))

    def _show(self, key: str, file: str) -> None:
        if it := self._item(key, file):
            self.tree.clearSelection()
            self.tree.setCurrentItem(it)
            self._unfold(it)
            self.tree.scrollToItem(it, QAbstractItemView.ScrollHint.PositionAtCenter)

    @staticmethod
    def _unfold(it: QTreeWidgetItem) -> None:
        while it := it.parent():
            it.setExpanded(True)

    def select(self, path: str) -> None:
        """`path` is a sound's key or a game file."""
        if not self.cat:
            self.want = path
            self._load()
            return
        r = self.cat.index.get(path) or next(iter(self.cat.of_file.get(path, [])), None)
        if not r:
            self.win.say("This Deadlock version no longer has this sound.")
            return
        i = max(0, self.cmb.findData(r.area))
        if self.cmb.itemData(i) != r.area:
            i = self.cmb.findData(MINE)
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.cmb.blockSignals(True)
        self.cmb.setCurrentIndex(i)
        self.cmb.blockSignals(False)
        self._fill()
        self._show(r.key, path if path != r.key and len(r.files) > 1 else "")


    def _targets(self) -> list[tuple[sound_catalog.Row, str]]:
        """Picked sounds as (sound, variation or "")."""
        if not self.cat:
            return []
        picked = [(it.data(0, PATH), it.data(0, FILE) or "") for it in self.tree.selectedItems() if it.data(0, PATH)]
        whole = {k for k, f in picked if not f}
        return [(self.cat.index[k], f) for k, f in dict.fromkeys(picked) if not f or k not in whole]

    def _place(self, r: sound_catalog.Row, file: str) -> list[int]:
        """Where its line is in the list, to sort by."""
        it, out = self._item(r.key, file), []
        while it:
            up = it.parent()
            out.insert(0, up.indexOfChild(it) if up else self.tree.indexOfTopLevelItem(it))
            it = up
        return out

    @staticmethod
    def _called(r: sound_catalog.Row, file: str) -> str:
        return r.name + (f", variation {r.files.index(file) + 1}" if file else "")

    def _locked(self, r: sound_catalog.Row, file: str) -> bool:
        return self.cat.is_step(file) if file else r.locked

    def _open(self) -> list[tuple[sound_catalog.Row, str]]:
        """The picked sounds that may be changed."""
        t = self._targets()
        if not t:
            raise ModError("First pick the sound you want to change.")
        free = [x for x in t if not self._locked(*x)]
        if not free:
            raise ModError(sound_catalog.FOOTSTEP_TEXT)
        return free

    def _state(self, r: sound_catalog.Row, file: str) -> dict[str, Any]:
        """The player's change as {sounds, mute, keep}, whichever kind of edit holds it."""
        s = self.win.studio
        if r.event and not file:
            e = s.edit("soundevent", r.key)
            if e.get("sounds") or e.get("mute") or len(r.files) != 1:
                return {"sounds": e.get("sounds") or [], "mute": bool(e.get("mute")), "keep": bool(e.get("keep"))}
        e = s.edit("sound", file or r.files[0])
        one = {k: e[k] for k in ("file", "volume", "start", "end", "loop") if k in e}
        return {"sounds": [one] if one.get("file") else [], "mute": bool(e.get("mute")), "keep": False}

    def _edits(self, r: sound_catalog.Row, file: str, state: dict[str, Any]) -> list[dict[str, Any]]:
        name = r.name + (f" {r.files.index(file) + 1}" if file else "")
        hero = next((h for h in self.win.game.heroes() if h["id"] == r.area), None)
        about = {"label": f"{hero['name']}: {name}", "hero": hero["id"]} if hero else {"label": name}
        mute, sounds = bool(state.get("mute")), copy.deepcopy(state.get("sounds") or [])
        if r.event and not file:
            e = {"type": "soundevent", "path": r.key, **about}
            if mute:
                e["mute"] = True
            elif sounds:
                e.update(sounds=sounds, **({"keep": True} if state.get("keep") else {}))
            singles = [f for f in r.files if self.win.studio.has("sound", f)]
            if (mute or sounds) and state.get("keep"):
                singles = []
            elif mute or sounds or self.win.studio.has("soundevent", r.key):
                singles = [f for f in singles if {x.key for x in self.cat.of_file[f]} == {r.key}]
            return [e, *({"type": "sound", "path": f} for f in singles)]
        before = []
        if r.event and (mute or sounds) and (whole := self.win.studio.edit("soundevent", r.key)) and (whole.get("mute") or whole.get("sounds")) and not whole.get("keep"):

            if len(whole.get("sounds") or []) > len(r.files) or any({x.key for x in self.cat.of_file[f]} != {r.key} or self.cat.is_step(f) for f in r.files):
                raise ModError("The whole sound is already replaced. Undo that first, then change single variations.")
            before = [{"type": "soundevent", "path": r.key}]
            for i, f in enumerate(r.files):
                if f != file:
                    one = {"mute": True} if whole.get("mute") else whole["sounds"][i % len(whole["sounds"])]
                    before.append({"type": "sound", "path": f, **about, "label": f"{hero['name'] + ': ' if hero else ''}{r.name} {i + 1}", **one})
        e = {"type": "sound", "path": file or r.files[0], **about}
        if mute:
            e["mute"] = True
        elif sounds:
            e.update(sounds[0])
        return [*before, e]

    def _store(self, changes: list[tuple[sound_catalog.Row, str, dict[str, Any]]]) -> None:
        for r, f, _s in changes:
            self.stamps[r.key, f] = self.stamps.get((r.key, f), 0) + 1
        with self.win.studio.one_step():
            for c in changes:
                self.win.studio.put_all(self._edits(*c))
        self.win.studio.touch("sound", changes[0][0].key if len(changes) == 1 else "")

    def on_change(self, kind: str, path: str) -> None:
        if kind in ("", "sound", "soundevent", "-"):
            if self.cmb.currentData() == MINE and kind != "-":
                self._fill()
            else:
                self._marks()
                self._refresh()

    def on_hide(self) -> None:
        self.stop()

    def _picked(self) -> None:
        if self.filling:
            return
        self.turn = self.own = 0
        self._refresh()
        t = self._targets()
        if self.waiting[1] and t and self.isVisible():
            (_name, file), self.waiting = self.waiting, ("", "")
            self.stop()
            QTimer.singleShot(0, lambda: self.import_sound(file))
            return
        if self.chk_auto.isChecked() and len(t) == 1 and self.isVisible():
            self._play_original()
        else:
            self.stop()

    def _refresh(self) -> None:
        t = self._targets()
        free = [x for x in t if not self._locked(*x)]
        states = [self._state(*x) for x in free]
        one = t[0] if len(t) == 1 else None
        self.b_old.setEnabled(bool(one and one[0].files))
        self.b_new.setEnabled(bool(one and states and states[0]["sounds"]))
        self.b_replace.setEnabled(bool(free))
        self.b_mute.setEnabled(any(not s["mute"] for s in states))
        self.b_add.setEnabled(bool(free) and all(r.event and not f for r, f in free))
        self.b_undo.setEnabled(any(s["sounds"] or s["mute"] for s in states) or any(not f and any(self.win.studio.has("sound", x) for x in r.files) for r, f in free))
        if not t:
            self.lbl.setText("Pick a sound to hear it. Hold Ctrl or Shift to pick several." if self.cat else "")
        elif not one:
            self.lbl.setText(f"<b>{len(t)} sounds picked</b>" + (f"<br><span style='color:{C['dim']}'>{len(t) - len(free)} of them are footsteps and stay as they are.</span>" if len(free) < len(t) else ""))
        else:
            self.lbl.setText(self._about(*one, states[0] if states else None))
        sounds = states[0]["sounds"] if one and states else []
        self.box.setVisible(bool(sounds))
        if not sounds:
            return
        self.own = min(self.own, len(sounds) - 1)
        self.cmb_own.clear()
        self.cmb_own.addItems([core.own_name(s["file"]) for s in sounds])
        self.cmb_own.setCurrentIndex(self.own)
        s = sounds[self.own]
        wav = s["file"].lower().endswith(".wav")
        for w in (self.wave, self.sl_volume, self.sl_pitch, self.chk_radio, self.chk_norm, self.chk_fade, self.b_match, self.chk_loop):
            w.setEnabled(wav)
        self.b_match.setEnabled(wav and bool(one[0].files))
        self.sl_volume.setValue(s.get("volume", 1))
        self.sl_pitch.setValue(s.get("pitch", 0))
        self.chk_radio.setChecked(bool(s.get("radio")))
        self.chk_norm.setChecked(bool(s.get("normalize")))
        self.chk_fade.setChecked(bool((s.get("fade_in") or 0) > 0 or (s.get("fade_out") or 0) > 0))
        self.chk_loop.setChecked(bool(s.get("loop")))
        self.wave.show_sound(None)
        try:
            src = modkit.source_path(s["file"])
        except ModError as exc:
            self.lbl.setText(self.lbl.text() + f"<br><span style='color:{C['accent']}'>{exc}</span>")
            return
        self.win.jobs.run("sound wave", lambda: measure(src), lambda m: self.wave.show_sound(m[0], m[1], s.get("start") or 0, s.get("end") or 0, s.get("volume", 1)), lambda _e: None)

    def _about(self, r: sound_catalog.Row, file: str, state: dict[str, Any] | None) -> str:
        dim = lambda x: f"<br><span style='color:{C['dim']}'>{x}</span>"  # noqa: E731
        out = f"<b>{r.name}</b>" + (f", variation {r.files.index(file) + 1}" if file else "") + f" <span style='color:{C['dim']}'>({r.group})</span>"
        if state is None:
            return out + dim(f"{sound_catalog.FOOTSTEP_TEXT}")
        n = len(state["sounds"])
        if state["mute"]:
            out += f"<br><span style='color:{C['accent']}'>Muted</span>"
        elif n:
            what = f"{n} sounds of yours take turns" if n > 1 else "Your own sound plays"
            out += f"<br><span style='color:{C['accent']}'>{what}{', mixed with the original' if state['keep'] else ''}</span>"
        elif not file and len(r.files) > 1:
            out += dim(f"The game picks one of {len(r.files)} variations at random. Replace changes all of them.")
        elif not r.files:
            out += dim("The game has no sound here yet. Press Replace to give it one.")
        users = {x.event or x.name for f in ([file] if file else r.files) for x in self.cat.of_file[f]} - {r.event or r.name}
        if r.event and not file and r.heirs:
            out += dim(f"{len(r.heirs)} other sounds are based on this one and change with it: {', '.join(sound_catalog.nice(u) for u in r.heirs[:3])}{f' and {len(r.heirs) - 3} more' if len(r.heirs) > 3 else ''}")
        elif users and (file or not r.event):
            out += dim(f"Also heard in {len(users)} other place{'s' * (len(users) > 1)}: {', '.join(sorted(sound_catalog.nice(u) for u in users)[:3])}{f' and {len(users) - 3} more' if len(users) > 3 else ''}. A change here changes those too.")
        return out


    def play(self, file: Path, loop: bool = False) -> None:
        from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
        if not self.player:
            self.player, self.out = QMediaPlayer(self), QAudioOutput(self)
            self.player.setAudioOutput(self.out)
            self.player.errorOccurred.connect(lambda _e, text: self.win.say(f"This sound could not be played: {text}"))
        self.player.setSource(QUrl.fromLocalFile(str(file)))
        self.player.setLoops(QMediaPlayer.Loops.Infinite if loop else 1)
        self.player.play()

    def stop(self) -> None:
        self.win.jobs.cancel("sound")
        if self.player:
            self.player.stop()

    def close_sounds(self) -> None:
        """The window closes: let go of the files that were played."""
        self.stop()
        if self.player:
            self.player.setSource(QUrl())
        if self.tmp:
            self.tmp.cleanup()
            self.tmp = None

    def _play_original(self) -> None:
        t = self._targets()
        if len(t) != 1 or not t[0][0].files:
            return
        r, file = t[0]
        path = file or r.files[self.turn % len(r.files)]
        self.turn += 1
        game = self.win.game
        self.win.jobs.run("sound", lambda: game.sound_file(path), self.play, busy="Opening the sound")

    def _play_new(self) -> None:
        t = self._targets()
        sounds = self._state(*t[0])["sounds"] if len(t) == 1 else []
        if not sounds:
            return
        s = sounds[min(self.own, len(sounds) - 1)]
        src = modkit.source_path(s["file"])
        if src.suffix.lower() != ".wav":
            self.play(src)
            return
        self.tmp = self.tmp or tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.count = getattr(self, "count", 0) + 1
        out = Path(self.tmp.name) / f"{self.count}.wav"

        def work() -> Path:
            modkit.write_wav(src, out, bool(s.get("loop")), **modkit.sound_options(s))
            return out

        self.win.jobs.run("sound", work, lambda f: self.play(f, bool(s.get("loop"))))


    def _export_pack(self) -> None:
        if not self.cat or not self.win.game:
            return
        area = self.cmb.currentData()
        rows = self.cat.search(self.search.text().strip(), area) if area not in (EVERYTHING, MINE) else self._changed() if area == MINE else []
        rows = [r for r in rows if not r.locked and r.files][:120]
        if not rows:
            raise ModError("There are no unlocked sounds in this view to export.")
        if folder := core.pick_folder(self, "Export sounds to folder"):
            game = self.win.game
            self.win.jobs.run("export sound pack", lambda: modkit.export_sound_pack(game, rows, Path(folder)),
                              lambda out: self.win.say(f"Exported {out[1]} sound{'s' if out[1] != 1 else ''} to {folder}."), busy="Exporting sound pack")

    def _import_pack(self) -> None:
        if not self.cat or not self.win.game:
            return
        folder = core.pick_folder(self, "Import sounds from folder")
        if not folder:
            return
        known: dict[str, str] = {}
        for r in self.cat.rows:
            if r.locked:
                continue
            for tag in (r.event, *(Path(f).stem for f in r.files)):
                if tag:
                    known.setdefault(tag.split(".")[-1].lower(), r.key)
                    known.setdefault(re.sub(r"[^a-z0-9_-]+", "_", tag.split(".")[-1].lower()).strip("_"), r.key)

        def work() -> list[tuple[str, str]]:
            matched = modkit.import_sound_pack(Path(folder), known)
            if not matched:
                raise ModError("No matching sound files were found in that folder.")
            out = []
            for key, f in matched:
                kept = import_audio(f, keep=True)
                out.append((key, kept))
            return out

        def ok(items: list[tuple[str, str]]) -> None:
            with self.win.studio.one_step():
                for key, kept in items:
                    r = self.cat.index.get(key)
                    if r:
                        self._save_row(r, [{"file": kept, "volume": 1.0, "start": 0.0, "end": 0.0}], False)
            self.win.say(f"Imported {len(items)} sound{'s' if len(items) != 1 else ''}.")

        self.win.jobs.run("import sound pack", work, ok, busy="Importing sound pack")

    def _save_row(self, r: sound_catalog.Row, sounds: list[dict[str, Any]], keep: bool = False) -> None:
        if r.event:
            self.put({"type": "soundevent", "path": r.key, "sounds": sounds, **({"keep": True} if keep else {})}, r.name, area=r.area)
        elif r.files:
            for i, f in enumerate(r.files):
                self.put({"type": "sound", "path": f, **sounds[i % len(sounds)]}, r.name, area=r.area)

    def _replace(self) -> None:
        self._open()
        if files := core.QFileDialog.getOpenFileNames(self, "Pick one or more sounds", "", core.SOUNDS)[0]:
            self.import_sounds(files)

    def _add(self) -> None:
        self._open()
        if files := core.QFileDialog.getOpenFileNames(self, "Pick one or more sounds to add", "", core.SOUNDS)[0]:
            self.import_sounds(files, add=True)

    def _dropped(self, key: tuple[str, str], files: list[str]) -> None:
        if not any((r.key, f) == key for r, f in self._targets()):
            self._show(*key)
        self.import_sounds(files)

    def wait_with(self, name: str, file: str) -> None:
        """This file goes onto the sound that is clicked next."""
        self.waiting = (name, file)
        self.win.say(f"Now click the sound in the list that \"{name}\" should replace.")

    def import_sound(self, file: str) -> None:
        self.import_sounds([file])

    def import_sounds(self, files: list[str], add: bool = False) -> None:
        targets = self._open()
        if add:
            targets = [(r, f) for r, f in targets if r.event and not f]
        each = False
        if len(files) == len(targets) > 1:
            files, targets = sorted(files, key=_by_name), sorted(targets, key=lambda t: self._place(*t))
            how = core.ask(self, "Several sounds", f"You picked {len(targets)} sounds and {len(files)} files. The first file by name is {Path(files[0]).name}, and the first sound in the list is "
                           f"{self._called(*targets[0])}.", [("each", "One file for each sound, in this order"), ("all", "The same for all sounds")])
            if not how:
                return
            each = how == "each"
        game = self.win.game
        if not add:
            for r, f in targets:
                self.stamps[r.key, f] = self.stamps.get((r.key, f), 0) + 1
        stamps = {(r.key, f): self.stamps.get((r.key, f), 0) for r, f in targets}

        def work() -> list[tuple[sound_catalog.Row, str, list[dict[str, Any]]]]:
            kept = [import_audio(f) for f in files]

            def settings(at: int) -> tuple[sound_catalog.Row, str, list[dict[str, Any]]]:
                r, f = targets[at]
                old, sounds = (f or (r.files[0] if r.files else "")), []
                loop, original = False, None
                if old and (at < MEASURED or each):
                    try:
                        loop, original = game.sound_loops(old), game.sound_file(old)
                    except (ModError, OSError):
                        pass
                for k in [kept[at]] if each else kept if r.event and not f else kept[:1]:
                    s: dict[str, Any] = {"file": k}
                    if original:
                        try:
                            s["volume"] = matching_volume(modkit.source_path(k), original)
                        except ModError:
                            pass
                    if loop:
                        s["loop"] = True
                    sounds.append(s)
                return r, f, sounds

            with ThreadPoolExecutor(4) as pool:
                out = list(pool.map(settings, range(len(targets))))
            for _r, _f, sounds in [] if each else out[MEASURED:]:
                for i, s in enumerate(sounds):
                    level = sorted(x[2][i].get("volume", 1) for x in out[:MEASURED] if i < len(x[2]))
                    s["volume"] = level[len(level) // 2] if level else 1
            return out

        def ok(done: list[tuple[sound_catalog.Row, str, list[dict[str, Any]]]]) -> None:
            changes = []
            done = [d for d in done if self.stamps.get((d[0].key, d[1]), 0) == stamps[d[0].key, d[1]] or add and (self._state(*d[:2])["sounds"] and not self._state(*d[:2])["mute"])]
            if not done:
                return
            for r, f, sounds in done:
                old = self._state(r, f)
                if add:
                    changes.append((r, f, {"sounds": old["sounds"] + sounds, "keep": old["keep"] or not old["sounds"]}))
                else:
                    changes.append((r, f, {"sounds": sounds}))
            self.own = 0
            self._store(changes)
            one_only = len(files) > 1 and not each and any(len(s) == 1 for _r, _f, s in done)
            self.win.say((f"{len(done)} sounds got a file each." if each else "Sound added." if add else f"{len(done)} sounds replaced." if len(done) > 1 else "Sound replaced.") + " Its volume matches the original; press \"Mine\" to hear it."
                         + (" Voice lines and single variations take one file, so only the first was used there." if one_only else ""))

        self.jobs_started += 1
        self.win.jobs.run(("import", "sound", self.jobs_started), work, ok, busy="Reading the sound")

    def _mute(self) -> None:
        self._store([(r, f, {"mute": True}) for r, f in self._open()])

    def _undo(self) -> None:
        self._store([(r, f, {}) for r, f in self._open()])

    def _pick_own(self, i: int) -> None:
        self.own = i
        self._refresh()
        self._play_new()

    def _change(self, **values: Any) -> None:
        """New settings for the sound of the player's that is shown."""
        t = self._targets()
        if len(t) != 1:
            return
        state = self._state(*t[0])
        if state["sounds"]:
            state["sounds"][min(self.own, len(state["sounds"]) - 1)].update(values)
            self._store([(*t[0], state)])

    def _remove_own(self) -> None:
        t = self._targets()
        state = self._state(*t[0])
        del state["sounds"][min(self.own, len(state["sounds"]) - 1)]
        self._store([(*t[0], state)])

    def _match(self) -> None:
        r, f = self._targets()[0]
        s, game, i = self._state(r, f)["sounds"][self.own], self.win.game, self.own
        old = f or r.files[0]

        def ok(v: float) -> None:
            if self._targets() == [(r, f)] and self.own == i:
                self._change(volume=v)

        self.win.jobs.run("sound match", lambda: matching_volume(modkit.source_path(s["file"]), game.sound_file(old)), ok)

    def _export(self) -> None:
        r, f = self._targets()[0]
        src = self.win.game.sound_file(f or r.files[max(0, self.turn - 1) % len(r.files)])
        if to := core.save_file(self, "Save the game's sound", str(Path.home() / f"{src.stem}{src.suffix}"), f"Sound (*{src.suffix})"):
            shutil.copyfile(src, to)
            self.win.say(f"Saved to {to}")

    def _menu(self, pos: Any) -> None:
        t = self._targets()
        if not t:
            return
        m = QMenu(self)
        for b, text in ((self.b_old, "Play original"), (self.b_new, "Play mine"), (None, ""), (self.b_replace, "Replace"), (self.b_add, "Add extra"), (self.b_mute, "Mute"), (self.b_undo, "Reset")):
            if b is None:
                m.addSeparator()
                continue
            a = m.addAction(text)
            a.setEnabled(b.isEnabled())
            a.triggered.connect(lambda _=False, x=b: x.click())
        m.addSeparator()
        a = m.addAction("Save the original as a file")
        a.setEnabled(self.b_old.isEnabled())
        a.triggered.connect(lambda _=False: self._export())
        m.exec(self.tree.viewport().mapToGlobal(pos))
