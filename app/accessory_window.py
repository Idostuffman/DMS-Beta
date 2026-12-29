"""The accessories: hats, glasses, wings and more to put on any hero. From the user's own collection and from other games on this PC."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QMimeData, QPoint, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QDrag, QFontMetrics, QIcon, QImage, QPixmap
from PySide6.QtWidgets import QAbstractItemView, QDialog, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout

import accessories as acc
import cosmetics
import model_swap
import modkit
import part_edit
from app import full_text
from app import mod_core as core
from app.icons import get_icon
from app.mod_widgets import button, label, open_size, row
from app.mod_preview import ACCESSORY
from app.theme import C
from app.widgets import SegmentedToggle
from modkit import ModError
from tools import taunt_studio_pipeline as pipe

FILTERS = (("", "Everything", ()), ("hat", "Head", ("hat",)), ("eyes", "Eyes", ("eyes",)), ("mouth", "Face", ("mouth",)), ("neck", "Neck", ("neck",)), ("chest", "Chest", ("chest",)),
           ("back", "Back", ("back",)), ("rest", "Arms and waist", ("shoulder_l", "shoulder_r", "waist", "hand_l", "hand_r")))
MINE = "mine"
ICON, WIDE = 104, 132
MODELS = core.MODEL_EXT

class Grid(QListWidget):
    """Pictures with their full names below; an item can be dragged onto the hero."""

    def __init__(self) -> None:
        super().__init__()
        self.setViewMode(QListWidget.ViewMode.IconMode)
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.setMovement(QListWidget.Movement.Static)
        self.setIconSize(QSize(ICON, ICON))
        self.setWordWrap(True)
        self.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.setUniformItemSizes(False)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setDragEnabled(True)

    def startDrag(self, _actions: Any) -> None:  # noqa: N802
        it = self.currentItem()
        if not it:
            return
        mime = QMimeData()
        mime.setData(ACCESSORY, str(it.data(Qt.ItemDataRole.UserRole)).encode())
        drag = QDrag(self)
        drag.setMimeData(mime)
        px = it.icon().pixmap(72, 72)
        drag.setPixmap(px)
        drag.setHotSpot(QPoint(px.width() // 2, px.height() // 2))
        drag.exec(Qt.DropAction.CopyAction)


class AccessoryWindow(QDialog):
    def __init__(self, win: Any) -> None:
        super().__init__(win)
        self.win = win
        self.games: list[cosmetics.GameContent] | None = None
        self.things: dict[str, Any] = {}
        self.icons: dict[str, QIcon] = {}
        self.asked: set[str] = set()
        self.setWindowTitle("Accessories")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.setMinimumSize(620, 420)
        open_size(self, 780, 700)
        self.setAcceptDrops(True)
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)
        self.lbl_top = label("")
        self.lbl_top.setStyleSheet("font-size: 12pt; font-weight: 600;")
        root.addWidget(self.lbl_top)
        root.addWidget(label("Drag an accessory onto your hero, double-click it, or click \"Put it on\" — it fits automatically and can be moved, turned, or resized afterward.", dim=True))
        self.cmb = full_text.FitCombo()
        self.cmb.setMinimumWidth(150)
        self.cmb.activated.connect(lambda _i: self.show_source())
        self.ed_find = QLineEdit(placeholderText="Search", clearButtonEnabled=True)
        self.ed_find.textChanged.connect(lambda _t: self._later.start())
        root.addLayout(row(label("From:", wrap=False), self.cmb, self.ed_find, stretch=2))
        self.kind = SegmentedToggle([(k, t, None) for k, t, _s in FILTERS])
        self.kind.changed.connect(lambda _k: self.fill())
        root.addWidget(self.kind)
        self.grid = Grid()
        self.grid.itemDoubleClicked.connect(lambda it: self.wear(it.data(Qt.ItemDataRole.UserRole)))
        self.grid.currentItemChanged.connect(lambda _a, _b: self._buttons())
        self.grid.verticalScrollBar().valueChanged.connect(lambda _v: self._pictures.start())
        root.addWidget(self.grid, 1)
        self.lbl_none = label("")
        root.addWidget(self.lbl_none)
        self.lbl_say = label("", dim=True)
        root.addWidget(self.lbl_say)
        self.b_wear = button("Put it on", lambda: self.wear(self._key()), primary=True)
        self.b_file = button("Add a model of mine", self._pick, "Any 3D model (GLB, FBX, OBJ, BLEND). It is kept here for all your heroes. You can also drop it on this window.")
        self.b_forget = button("Remove from my collection", self._forget, "Heroes that already wear it keep it")
        root.addLayout(row(self.b_wear, self.b_file, self.b_forget))
        self._later = QTimer(self, singleShot=True, interval=180)
        self._later.timeout.connect(self.fill)
        self._pictures = QTimer(self, singleShot=True, interval=90)
        self._pictures.timeout.connect(self._load_pictures)
        self._sources()


    def _sources(self) -> None:
        now = self.cmb.currentData()
        self.cmb.clear()
        self.cmb.addItem("My collection", MINE)
        for g in self.games or []:
            self.cmb.addItem(g.name, g.name)
        self.cmb.setCurrentIndex(max(0, self.cmb.findData(now)))

    def title(self) -> None:
        self.lbl_top.setText(f"Accessories for {self.win.hero['name']}" if self.win.hero else "Accessories")

    def refresh(self) -> None:
        self.title()
        if self.games is None:
            def ok(games: list[cosmetics.GameContent]) -> None:
                self.games = games
                self._sources()
                if games and not acc.mine():
                    self.cmb.setCurrentIndex(self.cmb.findData(games[0].name))
                    self.show_source()
                elif games:
                    self.lbl_say.setText(f"Also found on this PC: {', '.join(g.name for g in games)}. Choose it at the top to use its models.")

            self.win.jobs.run("source games", lambda: cosmetics.installed(pipe.load_manifest()), ok, lambda _e: None, light=True)
        self.show_source()

    def _game(self) -> cosmetics.GameContent | None:
        return next((g for g in self.games or [] if g.name == self.cmb.currentData()), None)

    def show_source(self) -> None:
        g, source = self._game(), self.cmb.currentData()
        self.lbl_say.setText("")
        if not g:
            self._take(acc.mine())
            return
        self._take([])
        self.lbl_none.setText(f"Reading the list of {g.name}")
        self.win.jobs.run("source list", lambda: g.items(modkit.CACHE), lambda items: self._take(items) if self.cmb.currentData() == source else None, self._failed, busy=f"Reading {g.name}")

    def _failed(self, exc: BaseException) -> None:
        self.lbl_none.setText(str(exc) if isinstance(exc, ModError) else "This game's files could not be read. Let Steam check them (Properties, Installed Files, Verify).")
        self.lbl_none.show()

    def _take(self, items: list[Any]) -> None:
        self.things = {t.key: t for t in items}
        self.fill()


    def fill(self) -> None:
        words = self.ed_find.text().lower().split()
        spots = next(s for k, _t, s in FILTERS if k == self.kind.current())
        show = [t for t in self.things.values() if (not spots or t.spot in spots) and all(w in t.name.lower() for w in words)]
        fm, blank = QFontMetrics(self.grid.font()), self._blank()
        self.grid.clear()
        high = 0
        for t in show:
            it = QListWidgetItem(self.icons.get(t.key) or blank, t.name)
            it.setData(Qt.ItemDataRole.UserRole, t.key)
            it.setToolTip(f"{t.name}\n{acc.SPOTS.get(t.spot, '')}".strip())
            it.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            high = max(high, fm.boundingRect(QRect(0, 0, WIDE - 14, 9999), int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignHCenter), t.name).height())
            self.grid.addItem(it)
        size = QSize(WIDE, ICON + high + 20)
        self.grid.setGridSize(size)
        for i in range(self.grid.count()):
            self.grid.item(i).setSizeHint(size)
        empty = ("Nothing here yet. Add a model of your own, or click a part of any hero on the Body and clothes page and press \"Keep as an accessory\". Cosmetics of Team Fortress 2 show up at the top when that game is installed."
                 if self.cmb.currentData() == MINE and not self.things else "Nothing fits this search.")
        self.lbl_none.setText("" if show else empty)
        self.lbl_none.setVisible(not show)
        self._buttons()
        self._pictures.start()

    def _blank(self) -> QIcon:
        return get_icon("hat", C["faint"])

    def _key(self) -> str:
        it = self.grid.currentItem()
        return it.data(Qt.ItemDataRole.UserRole) if it else ""

    def _buttons(self) -> None:
        self.b_wear.setEnabled(bool(self._key()))
        self.b_forget.setVisible(self.cmb.currentData() == MINE)
        self.b_forget.setEnabled(bool(self._key()))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._pictures.start()

    def _load_pictures(self) -> None:
        """Only for what can be seen; there can be thousands."""
        area = self.grid.viewport().rect().adjusted(0, -200, 0, 200)
        g, want = self._game(), []
        for i in range(self.grid.count()):
            it = self.grid.item(i)
            r = self.grid.visualItemRect(it)
            if r.top() > area.bottom():
                break
            k = it.data(Qt.ItemDataRole.UserRole)
            if r.intersects(area) and k not in self.icons and k not in self.asked:
                want.append(self.things[k])
        for part in (want[i:i + 12] for i in range(0, len(want), 12)):
            self.asked.update(t.key for t in part)
            self.win.jobs.run(("accessory pictures", part[0].key), lambda part=part: {t.key: self._picture(g, t) for t in part}, self._show_pictures, lambda _e: None, light=bool(g and g.tf2), idle=not (g and g.tf2))

    def _picture(self, g: cosmetics.GameContent | None, t: Any) -> QImage | None:
        im = None
        try:
            if g is None:
                if not t.picture.is_file():
                    acc.draw(t.file, self.win.game.blender, t.spot).save(t.picture)
                return QImage(str(t.picture))
            im = g.drawn(t, modkit.CACHE)
        except (ModError, OSError, ValueError, KeyError, IndexError):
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
            if (k := it.data(Qt.ItemDataRole.UserRole)) in got and k in self.icons:
                it.setIcon(self.icons[k])


    def wear(self, key: str) -> None:
        t, g = self.things.get(key), self._game()
        if not t:
            return
        panel = self.win.pages["models"].panel
        on = next((p for p in panel._stored() if p.get("name") == t.name and (p.get("model") or {}).get("spot") and p.get("on", True)), None) if panel.look and not g else None
        if on:
            what = core.ask(self, "Already on", f"{self.win.hero['name']} wears {t.name} already.", [("show", "Show me the one that is on"), ("more", "Put on a second one")])
            if what != "more":
                if what:
                    panel.open(on["id"])
                return
        self.win.wear(t.name, (lambda: g.take(t)) if g else t.take)


    def _pick(self) -> None:
        if f := core.pick_file(self, "Choose a model", core.MODELS):
            self.add_file(f)

    def add_file(self, file: str, wear: bool = False) -> None:
        f = Path(file)
        if f.suffix.lower() not in MODELS:
            raise ModError(f"{f.name} is not a 3D model. Use GLB, FBX, OBJ, GLTF, BLEND, STL or PLY.")
        name = f.stem.replace("_", " ").strip() or "Accessory"
        if old := next((t for t in acc.mine() if t.name == name), None):
            what = core.ask(self, "A new version?", f"{name} is in your collection already.", [("again", "This is a new version of it: use it everywhere in this mod"), ("new", "This is another one")])
            if not what:
                return
            if what == "again":
                self._renew(f, old, wear)
                return
        spot = core.ask(self, "Where is it worn?", f"Where does {f.name} belong?", [(k, acc.SPOTS[k]) for k in ("hat", "eyes", "mouth", "neck", "chest", "back", "waist", "hand_r")])
        if spot:
            self.win.jobs.run(("own accessory", str(f)), lambda: self._read(f, name, spot), lambda out: self._added(*out, wear), busy=f"Reading {f.name}")

    def _read(self, f: Path, name: str, spot: str) -> tuple[acc.Thing, str]:
        blender = self.win.game.blender
        t = acc.add_file(f, name, spot, blender)
        heavy = f"It has {t.points:,} points, so it is made lighter when a hero puts it on. " if t.points > model_swap.MAX_VERTS else ""
        return t, (heavy + model_swap.lost_looks(f, blender)).strip()

    def _added(self, t: acc.Thing, lost: str = "", wear: bool = False) -> None:
        self.asked.discard(t.key)
        self.show_mine(t.key)
        self.lbl_say.setText(f"{t.name} is in your collection. {lost}".strip())
        self.win.say(f"{t.name} is in your collection. {lost}".strip())
        if wear:
            self.wear(t.key)

    def _renew(self, f: Path, old: acc.Thing, wear: bool) -> None:
        """The corrected file takes the older one's place, in the collection and on every hero of this mod that wears it."""
        key, lighter = ("own accessory", str(f)), self.win.pages["models"].panel.lighter
        stop = lighter.begin(key)

        def work() -> tuple[acc.Thing, str, Any]:
            was = modkit.keep_import(old.file, old.name)
            before = model_swap.load_source(old.file, "")
            t, lost = self._read(f, old.name, old.spot)
            now, after = modkit.keep_import(t.file, t.name), model_swap.load_source(t.file, "")
            lighter.run(after, {}, stop)

            def change(e: dict[str, Any]) -> dict[str, Any] | None:
                mine = [p for p in e.get("parts") or [] if (p.get("model") or {}).get("file") == was] if e["type"] == "model" else []
                for p in mine:
                    p["model"] = {**part_edit.again(p["model"], before, after), "file": now}
                return e if mine else None

            acc.swap(old, t)
            return t, lost, change

        def ok(out: tuple[acc.Thing, str, Any]) -> None:
            t, lost, change = out
            studio = self.win.studio
            heroes = studio.change_everywhere(change)
            if heroes:
                for path in [e["path"] for e in studio.edits if e["type"] == "model"]:
                    studio.touch("model", path)
                studio.touch()
            self._added(t, lost, wear and not heroes)
            if heroes:
                everywhere = " in every version of this mod" if len(studio.versions) > 1 else ""
                self.win.say(f"The new {t.name} is on{everywhere}, with the same place and size as before. {lost}".strip())

        self.win.jobs.run(key, work, ok, busy=f"Reading {f.name}")

    def show_mine(self, key: str = "") -> None:
        self.cmb.setCurrentIndex(self.cmb.findData(MINE))
        self.kind.setCurrent("")
        self.ed_find.clear()
        self.show_source()
        for i in range(self.grid.count()):
            if self.grid.item(i).data(Qt.ItemDataRole.UserRole) == key:
                self.grid.setCurrentRow(i)

    def _forget(self) -> None:
        t = self.things.get(self._key())
        if t and core.ask(self, "Remove from my collection", f"Take {t.name} out of your collection? Heroes that already wear it keep it.", [("go", "Remove it")]):
            acc.forget(t.key)
            self.show_source()

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if any(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        files = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        event.acceptProposedAction()
        if files:
            QTimer.singleShot(0, lambda: self.add_file(files[0]))


__all__ = ["AccessoryWindow", "Grid"]
