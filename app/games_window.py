"""From other games: things to wear, weapons, characters, animations, sounds and pictures of other games on this PC and of the user's own folders."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QMimeData, QPoint, QRect, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDrag, QFontMetrics, QIcon, QImage, QPixmap
from PySide6.QtWidgets import QCheckBox, QDialog, QFileDialog, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

import modkit
import other_games
from app import full_text
from app import mod_core as core
from app.accessory_window import FILTERS, ICON, WIDE, Grid
from app.icons import get_icon
from app.mod_preview import ACCESSORY
from app.mod_widgets import button, label, open_size, row, scroll
from app.theme import C
from modkit import ModError
from tools import taunt_studio_pipeline as pipe

ROLE = Qt.ItemDataRole.UserRole
MARK = "game|"
ICONS = {"sounds": "speaker", "animations": "play", "weapons": "weapon", "characters": "hero", "models": "cube", "pictures": "cube"}
MOST = 400
ALL = "All"
HOW = {"wear": "Drag an item onto your hero, double-click it, or click \"Use it\" — it fits automatically and follows the body.",
       "weapons": "Drag a weapon onto the gun it should replace, or click \"Use it\" to place it in a hand or on the back.",
       "characters": "Double-click a character or click \"Use it\" to replace your hero's body — rigged automatically so all animations work.",
       "models": "Drag a model onto your hero, double-click it, or click \"Use it\" to choose how to apply it.",
       "animations": "Click any animation to preview it live on your hero. Nothing is added to your mod until you click \"Use it\".",
       "sounds": "Click a sound to preview it. Drag it onto any sound on the Sounds page, or click \"Use it\" to replace a hero sound.",
       "pictures": "Drag a picture onto your hero to place it as a decal, or click \"Use it\" to choose where it goes."}


def _flag() -> Path:
    return core.LAST_PROJECT.with_name("games.json")


def chosen() -> dict[str, Any]:
    """{"asked", "off": games not wanted, "folders": own ones}"""
    try:
        got = json.loads(_flag().read_text(encoding="utf-8"))
        return {"asked": bool(got.get("asked")), "off": [str(x) for x in got.get("off") or []], "folders": [str(x) for x in got.get("folders") or []]}
    except (OSError, ValueError, AttributeError):
        return {"asked": False, "off": [], "folders": []}


def remember(**what: Any) -> None:
    try:
        _flag().parent.mkdir(parents=True, exist_ok=True)
        _flag().write_text(json.dumps({**chosen(), **what}), encoding="utf-8")
    except OSError:
        pass


class Shops:
    """The games that were found, for the question and the window."""

    def __init__(self, win: Any) -> None:
        self.win = win
        self.all: list[other_games.Shop] | None = None
        self.shut: list[tuple[str, str]] = []
        self._lock = threading.Lock()

    def look(self, then: Callable[[], Any]) -> None:
        if self.all is not None:
            then()
            return

        def work() -> tuple[list[other_games.Shop], list[tuple[str, str]]]:
            own = []
            for f in chosen()["folders"]:
                try:
                    if Path(f).is_dir():
                        own.append(other_games.shop_for(Path(f)))
                except OSError:
                    continue
            return [*other_games.found(pipe.load_manifest()), *own], other_games.shut()

        def ok(got: tuple[list[other_games.Shop], list[tuple[str, str]]]) -> None:
            self.all, self.shut = got
            then()

        def fail(_exc: BaseException) -> None:
            self.all = []
            then()

        self.win.jobs.run("other games", work, ok, fail, light=True)

    @property
    def on(self) -> list[other_games.Shop]:
        off = chosen()["off"]
        return [s for s in self.all or [] if s.own or s.name not in off]

    def entries(self, s: other_games.Shop, kind: str) -> list[other_games.Entry]:
        with self._lock:
            return s.entries(kind)

    def prepare(self) -> None:
        """Makes the lists beside everything else, so that they are there when the window is opened."""
        for s in self.on:
            if not s.own:
                self.win.jobs.run(("other games list", s.name), lambda s=s: [len(self.entries(s, k)) for k in s.kinds()], lambda _n: None, lambda _e: None,
                                  busy=f"Making a list of {s.name}", idle=True)

    def add_folder(self, parent: QWidget, then: Callable[[other_games.Shop], Any]) -> None:
        f = QFileDialog.getExistingDirectory(parent, "A folder with models, sounds or pictures, or another game's folder")
        if f:
            self.add(Path(f), then)

    def add(self, folder: Path, then: Callable[[other_games.Shop], Any]) -> None:
        def work() -> other_games.Shop:
            s = other_games.shop_for(folder)
            if s.own and not any(s.entries(k) for k in s.kinds()):
                raise ModError(f"There are no models, sounds or pictures in {folder.name} that the studio can read.")
            return s

        def ok(s: other_games.Shop) -> None:
            if str(folder) not in chosen()["folders"]:
                remember(folders=[*chosen()["folders"], str(folder)])
            self.all = [x for x in self.all or [] if x.name != s.name] + [s]
            then(s)

        self.win.jobs.run("own folder", work, ok, busy=f"Looking into {folder.name}")


class Question(QDialog):
    """Asked once, after the setup."""

    def __init__(self, win: Any, then: Callable[[], Any]) -> None:
        super().__init__(win)
        self.win, self.shops, self.then = win, win.shops, then
        self.setWindowTitle("Other games")
        self.setMinimumWidth(560)
        open_size(self, 640, 420)
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)
        head = label("Do you want to use things from other games?")
        head.setStyleSheet("font-size: 16pt; font-weight: 600;")
        root.addWidget(head)
        root.addWidget(label("Found on this PC. Tick the games you want to browse — nothing is copied until you use an item, and your game files are never modified.", dim=True))
        inner = QWidget()
        self.lay = QVBoxLayout(inner)
        self.lay.setContentsMargins(0, 0, 6, 0)
        self.lay.setSpacing(8)
        self.ticks: dict[str, QCheckBox] = {}
        self.lay.addStretch(1)
        for s in self.shops.all or []:
            self._line(s)
        for name, why in self.shops.shut:
            c = QCheckBox(f"{name}: can't be read yet. {why}")
            c.setEnabled(False)
            self.lay.insertWidget(self.lay.count() - 1, c)
        root.addWidget(scroll(inner), 1)
        root.addWidget(label("You find it all later under \"From other games\", below the list of heroes.", dim=True))
        self.b_folder = button("Add a folder", lambda: self.shops.add_folder(self, self._line), "Models, sounds or pictures you have downloaded")
        self.b_not = button("Not now", self.reject)
        self.b_go = button("Continue", self.accept, primary=True)
        root.addLayout(row(self.b_folder, label(""), self.b_not, self.b_go, stretch=1))
        self.finished.connect(self._done)

    def _line(self, s: other_games.Shop) -> None:
        if s.name in self.ticks:
            return
        kinds = [other_games.KINDS[k].lower() for k in s.kinds()]
        self.ticks[s.name] = c = QCheckBox(f"{s.name}: {', '.join(kinds)}")
        c.setChecked(True)
        c.setEnabled(not s.own)
        self.lay.insertWidget(self.lay.count() - 1, c)

    def _done(self, result: int) -> None:
        if result:
            remember(asked=True, off=[n for n, c in self.ticks.items() if not c.isChecked()])
            self.shops.prepare()
        else:
            remember(asked=True)
        self.then()


def ask_once(win: Any, then: Callable[[], Any]) -> None:
    """The question, if it was never asked and there is something to ask about; then goes on."""
    if chosen()["asked"]:
        then()
        return

    def ok() -> None:
        if win.shops.all:
            Question(win, then).open()
        else:
            then()

    win.shops.look(ok)


class Shelf(Grid):
    """What is dragged from here is a file for everything but accessories and animations."""

    def __init__(self, owner: "GamesWindow") -> None:
        super().__init__()
        self.owner = owner

    def startDrag(self, _actions: Any) -> None:  # noqa: N802
        it = self.currentItem()
        mime = self.owner.mime() if it else None
        if not mime:
            return
        drag = QDrag(self)
        drag.setMimeData(mime)
        px = it.icon().pixmap(72, 72)
        drag.setPixmap(px)
        drag.setHotSpot(QPoint(px.width() // 2, px.height() // 2))
        drag.exec(Qt.DropAction.CopyAction)


class GamesWindow(QDialog):
    def __init__(self, win: Any) -> None:
        super().__init__(win)
        self.win, self.shops = win, win.shops
        self.things: dict[str, other_games.Entry] = {}
        self.show_: list[other_games.Entry] = []
        self.icons: dict[str, QIcon] = {}
        self.asked: set[str] = set()
        self.playing = False
        self._watched = ("", None)
        self.setWindowTitle("From other games")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.setMinimumSize(660, 440)
        open_size(self, 940, 720)
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)
        head = label("From other games")
        head.setStyleSheet("font-size: 13pt; font-weight: 600;")
        self.lbl_count = label("", dim=True, wrap=False)
        root.addLayout(row(head, label(""), self.lbl_count, stretch=1))
        self.cmb = full_text.FitCombo()
        self.cmb.setMinimumWidth(170)
        self.cmb.activated.connect(lambda _i: self._source_picked())
        self.ed_find = QLineEdit(placeholderText="Search", clearButtonEnabled=True)
        self.ed_find.textChanged.connect(lambda _t: self._later.start())
        self.cmb_group = full_text.FitCombo()
        self.cmb_group.setMinimumWidth(130)
        self.cmb_group.activated.connect(lambda _i: self.fill())
        root.addLayout(row(label("From:", wrap=False), self.cmb, self.ed_find, self.cmb_group, stretch=2))
        self.kinds = QListWidget()
        self.kinds.setMaximumWidth(150)
        self.kinds.setMinimumWidth(130)
        self.kinds.setStyleSheet("QListWidget::item { padding: 6px 10px; }")
        self.kinds.currentRowChanged.connect(lambda _r: self.show_kind())
        self.grid = Shelf(self)
        self.grid.itemClicked.connect(lambda _it: self.sample())
        self.grid.itemDoubleClicked.connect(lambda _it: self.use() if self.kind not in ("sounds", "animations") else None)
        self.grid.currentItemChanged.connect(lambda _a, _b: self._buttons())
        self.grid.verticalScrollBar().valueChanged.connect(self._scrolled)
        root.addLayout(row(self.kinds, self.grid, stretch=1), 1)
        self.lbl_how = label("", dim=True)
        root.addWidget(self.lbl_how)
        self.lbl_none = label("")
        self.lbl_none.hide()
        root.addWidget(self.lbl_none)
        self.b_use = button("Use it", self.use, primary=True)
        self.b_play = button(" Play", self.sample)
        self.b_play.setIcon(get_icon("play", C["text"]))
        self.b_folder = button(" Add a folder", lambda: self.shops.add_folder(self, self._new_source), "Models, sounds or pictures you have downloaded, or another game's folder")
        self.b_folder.setIcon(get_icon("folder", C["text"]))
        self.b_forget = button("Remove this folder from the list", self._forget, "The folder itself stays as it is")
        root.addLayout(row(self.b_use, self.b_play, label(""), self.b_forget, self.b_folder, stretch=2))
        self._later = QTimer(self, singleShot=True, interval=180)
        self._later.timeout.connect(self.fill)
        self._pictures = QTimer(self, singleShot=True, interval=90)
        self._pictures.timeout.connect(self._load_pictures)
        win.preview.vp.worn.connect(self._dropped)
        self.finished.connect(lambda _r: self._quiet())


    @property
    def shop(self) -> other_games.Shop | None:
        return next((s for s in self.shops.all or [] if s.name == self.cmb.currentData()), None)

    @property
    def kind(self) -> str:
        it = self.kinds.currentItem()
        return it.data(ROLE) if it else ""

    @property
    def entry(self) -> other_games.Entry | None:
        it = self.grid.currentItem()
        return self.things.get(it.data(ROLE)) if it else None

    def refresh(self, kind: str = "") -> None:
        self.lbl_none.setText("Looking for games on this PC")
        self.shops.look(lambda: self._sources(kind=kind))

    def _sources(self, name: str = "", kind: str = "") -> None:
        now = name or self.cmb.currentData()
        self.cmb.clear()
        for s in self.shops.on:
            self.cmb.addItem(s.name, s.name)
        off = [s.name for s in self.shops.all or [] if s not in self.shops.on]
        for n in off:
            self.cmb.addItem(f"{n} (not in your list yet)", n)
        self.cmb.setCurrentIndex(max(0, self.cmb.findData(now)))
        self._source_picked(kind)

    def _new_source(self, s: other_games.Shop) -> None:
        self._sources(s.name)

    def _forget(self) -> None:
        if (s := self.shop) and s.own:
            remember(folders=[f for f in chosen()["folders"] if Path(f) != s.root])
            self.shops.all = [x for x in self.shops.all or [] if x is not s]
            self._sources()

    def _source_picked(self, kind: str = "") -> None:
        s = self.shop
        if s and s.name in (off := chosen()["off"]):
            remember(off=[n for n in off if n != s.name])
            self._sources(s.name, kind)
            return
        was = kind or self.kind
        self.kinds.blockSignals(True)
        self.kinds.clear()
        for k in s.kinds() if s else []:
            it = QListWidgetItem(other_games.KINDS[k], self.kinds)
            it.setData(ROLE, k)
        at = next((i for i in range(self.kinds.count()) if self.kinds.item(i).data(ROLE) == was), 0)
        self.kinds.setCurrentRow(at)
        self.kinds.blockSignals(False)
        self.b_forget.setVisible(bool(s and s.own))
        self.show_kind()

    def show_kind(self) -> None:
        s, kind = self.shop, self.kind
        self.things, self.show_ = {}, []
        self.cmb_group.clear()
        self.lbl_how.setText(HOW.get(kind, ""))
        self.b_play.setVisible(kind in ("sounds", "animations"))
        self.fill()
        if not s:
            self.lbl_none.setText("There is no other game on this PC that can be read. Press \"Add a folder\" for models, sounds or pictures you have downloaded.")
            self.lbl_none.show()
            return
        self.lbl_none.setText(f"Making the list of {s.name}")
        self.lbl_none.show()

        def ok(got: list[other_games.Entry]) -> None:
            if s is not self.shop or kind != self.kind:
                return
            self.things = {e.key: e for e in got}
            groups = [(t, k) for k, t, _s in FILTERS if k] if kind == "wear" else [(g, g) for g in dict.fromkeys(e.group for e in got) if g]
            self.cmb_group.addItem(ALL, "")
            for text, g in groups:
                self.cmb_group.addItem(text, g)
            self.cmb_group.setVisible(len(groups) > 1)
            self.fill()

        self.win.jobs.run("shop list", lambda: self.shops.entries(s, kind), ok, self._failed, light=True)

    def _failed(self, exc: BaseException) -> None:
        self.lbl_none.setText(str(exc) if isinstance(exc, ModError) else "This game's files could not be read. Let Steam check them (Properties, Installed Files, Verify).")
        self.lbl_none.show()


    def fill(self) -> None:
        asked, group = self.ed_find.text().lower().split(), self.cmb_group.currentData() or ""
        spots = next((s for k, _t, s in FILTERS if k == group), ()) if self.kind == "wear" else ()
        self.show_ = [e for e in self.things.values() if (not group or (e.spot in spots if self.kind == "wear" else e.group == group))
                      and all(w in f"{e.name} {e.file if self.kind == 'sounds' else '' if self.kind == 'pictures' else e.group}".lower() for w in asked)]
        was = self.grid.currentItem().data(ROLE) if self.grid.currentItem() else ""
        self.grid.clear()
        self._more()
        if at := next((i + 1 for i in range(self.grid.count()) if self.grid.item(i).data(ROLE) == was), 0):
            self.grid.setCurrentRow(at - 1)
        self.lbl_none.setText("" if self.show_ else "Nothing fits this search." if self.things else "There is nothing of this kind here.")
        self.lbl_none.setVisible(not self.show_)
        kind_name = other_games.KINDS.get(self.kind, "items").lower()
        self.lbl_count.setText("" if not self.things else f"{len(self.show_):,} {kind_name}" if len(self.show_) == len(self.things) else f"{len(self.show_):,} of {len(self.things):,} {kind_name}")
        self._buttons()

    def _more(self) -> None:
        """The next rows. All of twenty thousand sounds at once would take seconds."""
        fm, blank = QFontMetrics(self.grid.font()), get_icon(ICONS.get(self.kind, "hat"), C["faint"])
        part = self.show_[self.grid.count():][:MOST]
        side = 40 if self.kind == "sounds" else ICON
        self.grid.setIconSize(QSize(side, side))
        high = self.grid.gridSize().height() - side - 20 if self.grid.count() else 0
        for e in part:
            text = e.name + (f"\n{e.seconds:.1f} s" if e.seconds else "")
            it = QListWidgetItem(self.icons.get(e.key) or blank, text)
            it.setData(ROLE, e.key)
            it.setToolTip(f"{e.name}\n{e.file if self.kind == 'sounds' else e.group}".strip())
            it.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            high = max(high, fm.boundingRect(QRect(0, 0, WIDE - 14, 9999), int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignHCenter), text).height())
            self.grid.addItem(it)
        size = QSize(WIDE, side + high + 20)
        self.grid.setGridSize(size)
        for i in range(self.grid.count()):
            self.grid.item(i).setSizeHint(size)
        self._pictures.start()

    def _scrolled(self, at: int) -> None:
        if self.grid.count() < len(self.show_) and at > self.grid.verticalScrollBar().maximum() - 600:
            self._more()
        self._pictures.start()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._pictures.start()

    def _buttons(self) -> None:
        self.b_use.setEnabled(self.entry is not None)
        self.b_play.setEnabled(self.entry is not None)

    def _load_pictures(self) -> None:
        """Only for what can be seen."""
        s, area, want = self.shop, self.grid.viewport().rect().adjusted(0, -150, 0, 250), []
        if not s or self.kind == "sounds":
            return
        for i in range(self.grid.count()):
            it = self.grid.item(i)
            r = self.grid.visualItemRect(it)
            if r.top() > area.bottom():
                break
            if r.intersects(area) and (k := it.data(ROLE)) not in self.icons and f"{s.name}|{k}" not in self.asked:
                want.append(self.things[k])
        many = 2 if self.kind in ("characters", "models") else 8
        for part in (want[i:i + many] for i in range(0, len(want), many)):
            self.asked.update(f"{s.name}|{e.key}" for e in part)
            self.win.jobs.run(("shop pictures", s.name, part[0].key), lambda part=part: {e.key: self._picture(s, e) for e in part}, self._show_pictures, lambda _e: None, light=True)

    @staticmethod
    def _picture(s: other_games.Shop, e: other_games.Entry) -> QImage | None:
        try:
            im = s.picture(e)
        except Exception:  # noqa: BLE001
            return None
        if im is None:
            return None
        im = im.convert("RGBA")
        im.thumbnail((ICON * 2, ICON * 2))
        return QImage(im.tobytes(), im.width, im.height, im.width * 4, QImage.Format.Format_RGBA8888).copy()

    def _show_pictures(self, got: dict[str, QImage | None]) -> None:
        for k, im in got.items():
            if im is not None and not im.isNull():
                self.icons[k] = QIcon(QPixmap.fromImage(im))
        for i in range(self.grid.count()):
            it = self.grid.item(i)
            if (k := it.data(ROLE)) in got and k in self.icons:
                it.setIcon(self.icons[k])


    def sample(self) -> None:
        """Plays the sound, or lets the hero that is open do the animation. The mod stays as it is."""
        s, e = self.shop, self.entry
        if not s or not e:
            return
        if e.kind == "sounds":
            self.win.jobs.run("shop sound", lambda: s.file(e), lambda f: self.win.pages["sounds"].play(f), busy="Opening the sound")
        elif e.kind == "animations":
            clip = self._clip()
            self.playing = True
            self.win.preview.play(clip, version={"type": "animation", "path": clip, "taunt": s.taunt(e), "hide_weapon": True}, title=f"{e.name}, from {s.name}")

    def _clip(self) -> str:
        """A place of this hero to show an animation at; any one with the whole body does."""
        p = self.win.preview
        if not p.look:
            raise ModError("Pick a hero first, and wait until it is loaded.")
        clip = p.idle_clip or next(iter(self.win.pages["animations"].clips), "")
        if not clip:
            raise ModError(f"{p.look.hero['name']} has no animations.")
        return clip

    def _quiet(self) -> None:
        self.win.pages["sounds"].stop()
        if self.playing:
            self.playing = False
            if self.win.preview.look and self.win.preview._version and (self.win.preview._version.get("taunt") or {}).get("from"):
                self.win.preview.still()


    def mime(self) -> QMimeData | None:
        s, e = self.shop, self.entry
        if not s or not e:
            return None
        mime = QMimeData()
        if e.kind in ("wear", "animations"):
            mime.setData(ACCESSORY, f"{MARK}{e.key}".encode())
        else:
            try:
                mime.setUrls([QUrl.fromLocalFile(str(s.file(e)))])
            except ModError as exc:
                self.win.error(exc)
                return None
        return mime

    def _dropped(self, key: str) -> None:
        if key.startswith(MARK):
            self.use()

    def use(self) -> None:
        s, e, win = self.shop, self.entry, self.win
        if not s or not e:
            return
        win.need_game(True)
        if e.kind == "wear":
            win.wear(e.name, lambda: s.take(e))
        elif e.kind == "animations":
            page, taunt = win.pages["animations"], s.taunt(e)
            self.playing = False
            win.show_page("animations")
            how = core.ask(self, "Use this animation", f"When should {win.hero['name']} do \"{e.name}\"?",
                           [("here", f"In place of: {core.clip_name(page.path)}"), ("next", "In place of another one, which I click next")]) if page.path and page.b_replace.isEnabled() else "next"
            if how == "here":
                page._use_taunt(taunt)
            elif how:
                page.wait_with(e.name, taunt)
        else:
            win.jobs.run("shop file", lambda: s.file(e), lambda f: self._file(e, str(f)), busy=f"Reading {e.name}")

    def _file(self, e: other_games.Entry, f: str) -> None:
        win = self.win
        if e.kind == "characters":
            win.show_page("models")
            win.pages["models"].import_model(f)
        elif e.kind == "weapons":
            how = core.ask(self, "Use this weapon", f"Where should {e.name} go?", [("part", "In place of the gun or another part, which I click next"), ("hand_r", "Into the right hand"),
                                                                                 ("hand_l", "Into the left hand"), ("back", "On the back")])
            if how == "part":
                win.show_page("models")
                win.pages["models"].panel.wait_with(f)
            elif how:
                win.wear(e.name, lambda: {"file": modkit.keep_import(f), "add": True, "spot": how})
        elif e.kind == "sounds":
            page = win.pages["sounds"]
            win.show_page("sounds")
            t = page._targets()
            how = core.ask(self, "Use this sound", "Which sound should it replace?", [("here", f"In place of: {page._called(*t[0])}" if len(t) == 1 else f"In place of the {len(t)} sounds that are picked"),
                                                                                    ("next", "In place of another one, which I click next")]) if t else "next"
            if how == "here":
                page.import_sound(f)
            elif how:
                page.wait_with(e.name, f)
        else:
            win.take_file(f)


__all__ = ["GamesWindow", "Question", "Shops", "ask_once", "chosen", "remember"]
