"""Map and Hideout: the light over the picture, and the sky, both with a preview."""

from __future__ import annotations

import copy
from typing import Any

import numpy as np
from PIL import Image
from PySide6.QtCore import QRect, QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QDialog, QHBoxLayout, QListWidget, QListWidgetItem, QSizePolicy, QVBoxLayout, QWidget

import modkit
import world
from app import full_text
from app import mod_core as core
from app.hud_window import STREET, head, same_keys
from app.mod_widgets import PATH, Percent, button, label, open_size, row, scroll
from app.widgets import SegmentedToggle

GAME = "As in the game"


class Picture(QWidget):
    """A picture as large as it fits."""

    def __init__(self, least: tuple[int, int]) -> None:
        super().__init__()
        self.image: QImage | None = None
        self.setMinimumSize(*least)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def show_(self, image: QImage | None) -> None:
        self.image = image
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        if self.image is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        s = self.image.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        p.drawImage(QRect((self.width() - s.width()) // 2, (self.height() - s.height()) // 2, s.width(), s.height()), self.image)
        p.end()


class WorldWindow(QDialog):
    def __init__(self, win: Any) -> None:
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Map and Hideout")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.setMinimumSize(960, 520)
        open_size(self, 1240, 800)
        self.game: Any = None
        self._loading = False
        self.e: dict[str, Any] = {}
        self.street = np.asarray(Image.open(STREET).convert("RGB")).astype(np.float32) / 255
        self.names: dict[str, str] = {}
        self.now: dict[str, dict[str, str]] = {}
        self.asked: set[str] = set()
        root = QHBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(12)
        left = QVBoxLayout()
        self.pic = Picture((480, 240))
        left.addWidget(self.pic, 3)
        left.addWidget(label("A street of the match map in your light. The glow only shows in the game.", dim=True))
        self.sky = Picture((480, 130))
        left.addWidget(self.sky, 2)
        self.lbl_sky = label("", dim=True)
        left.addWidget(self.lbl_sky)
        root.addLayout(left, 1)

        side = QWidget()
        col = QVBoxLayout(side)
        col.setContentsMargins(0, 0, 8, 0)
        col.setSpacing(5)
        col.addWidget(head("Light"))
        col.addWidget(label("For matches and the Hideout together, because the game uses one setting for both.", dim=True))
        self.light = {}
        for k, (text, lo, hi, std) in world.LIGHT.items():
            s = self.light[k] = Percent(text, lo, hi, std, " steps", 1) if k == "bright" else Percent(text, lo, hi, std)
            s.value_changed.connect(lambda v, k=k: self._set_light(k, round(v, 2)))
            s.edit_finished.connect(self._keep)
            col.addWidget(s)
        self.b_light = button("Light as in the game", self._no_light)
        col.addLayout(row(self.b_light))

        col.addWidget(head("Sky"))
        self.place = SegmentedToggle([(k, name, None) for k, (name, _m) in world.PLACES.items()])
        self.place.changed.connect(lambda _k: self._show())
        col.addWidget(self.place)
        self.list = QListWidget()
        full_text.wrap(self.list)
        self.list.setIconSize(QSize(112, 56))
        self.list.setMinimumHeight(250)
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.itemClicked.connect(lambda it: self._use(it.data(PATH)))
        self.list.verticalScrollBar().valueChanged.connect(lambda _v: self._soon.start())
        col.addWidget(self.list, 1)
        self.s_sky = Percent("Brightness", -3, 3, 0, " steps", 1)
        self.s_sky.value_changed.connect(lambda v: self._set_sky("bright", round(v, 1)))
        self.s_sky.edit_finished.connect(self._keep)
        col.addWidget(self.s_sky)
        self.b_own = button("Use my own picture", self._pick, "Best is a panorama twice as wide as high, such as 4096 × 2048", primary=True)
        col.addLayout(row(self.b_own))

        col.addWidget(head("Posters, signs and furniture"))
        col.addLayout(row(button("Posters and signs", lambda: self._pictures("Posters and signs"), "Opens them on the Icons and portraits page"),
                          button("Hideout pictures", lambda: self._pictures("Hideout"), "Rugs, portraits, boards and more")))
        col.addWidget(label("Lamps, shadows and the shape of houses are built into the map file. A mod can't change those.", dim=True))
        col.addWidget(label("For the Sandbox and the Hideout on this PC, the studio can change the built-in light:", dim=True))
        col.addLayout(row(button("Light of the map", win.open_map_light, "The light on walls, floor and heroes, the sky and the sun")))
        area = scroll(side)
        area.setFixedWidth(400)
        root.addWidget(area)
        self._soon = QTimer(self, singleShot=True, interval=90)
        self._soon.timeout.connect(self._pictures_of_skies)
        same_keys(self, win)
        win.studio.changed.connect(self._changed)
        self._load()


    def _load(self) -> None:
        game = self.win.game
        self.asked.clear()

        def ok(got: tuple[dict[str, dict[str, str]], dict[str, str]]) -> None:
            self.game = game
            self.now, self.names = got
            self.list.clear()
            for key, name in (("", GAME), *self.names.items()):
                it = QListWidgetItem(name, self.list)
                it.setData(PATH, key)
                px = QPixmap(112, 56)
                px.fill(Qt.GlobalColor.black)
                it.setIcon(QIcon(px))
                it.setSizeHint(QSize(300, 64))
            self.refresh()

        self.win.jobs.run("world look", lambda: (world.places(game), world.skies(game)), ok, busy="Looking at the maps")
        self.refresh()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._soon.start()

    def _file_of(self, key: str) -> str:
        return key or self.now.get(self.place.current(), {}).get("sky", "")

    def _pictures_of_skies(self) -> None:
        """Only for what can be seen; each takes a moment the first time."""
        game, area = self.win.game, self.list.viewport().rect().adjusted(0, -80, 0, 160)
        for i in range(self.list.count()):
            it = self.list.item(i)
            f = self._file_of(it.data(PATH))
            if f and f not in self.asked and self.list.visualItemRect(it).intersects(area):
                self.asked.add(f)
                self.win.jobs.run(("sky", f), lambda f=f: QImage(str(world.sky_picture(game, f))), lambda im, f=f: self._sky_icon(f, im), lambda _e, f=f: self.asked.discard(f), idle=True)

    def _sky_icon(self, file: str, im: QImage) -> None:
        for i in range(self.list.count()):
            if self._file_of(self.list.item(i).data(PATH)) == file:
                self.list.item(i).setIcon(QIcon(QPixmap.fromImage(im)))


    def _how(self) -> dict[str, Any]:
        return (self.e.get("sky") or {}).get(self.place.current()) or {}

    def refresh(self) -> None:
        self.e = self.win.studio.edit("world", "world")
        self._show()

    def _show(self) -> None:
        self._loading = True
        light, sky, key = self.e.get("light") or {}, self._how(), self.place.current()
        own = (self.e.get("textures") or {}).get(key, "")
        for k, s in self.light.items():
            s.setValue(light.get(k, world.LIGHT[k][3]))
        self.s_sky.setValue(sky.get("bright", 0))
        self.b_light.setEnabled(bool(light))
        for i in range(self.list.count()):
            it = self.list.item(i)
            if not own and it.data(PATH) == sky.get("from", ""):
                self.list.setCurrentItem(it)
        if own:
            self.list.clearSelection()
        self._loading = False
        self._street()
        name = world.PLACES[key][0]
        self.lbl_sky.setText(f"The sky of the {name.lower()}: " + (core.own_name(own) if own else self.names.get(sky.get("from", ""), "the game's own")) + ". It is drawn once around, so its left and right edges meet.")
        self._big_sky()
        self._soon.start()

    def _street(self) -> None:
        a = world.grade(self.street, self.e.get("light") or {}) if self.e.get("light") else self.street
        self.pic.show_(core.to_qimage((a * 255 + 0.5).astype(np.uint8)))

    def _big_sky(self) -> None:
        game, own = self.win.game, (self.e.get("textures") or {}).get(self.place.current(), "")
        file, bright, light = self._file_of(self._how().get("from", "")), float(self._how().get("bright", 0)), dict(self.e.get("light") or {})
        if not (file or own):
            return

        def work() -> QImage:
            im = world.own_sky(modkit.open_picture(modkit.source_path(own))).resize((1024, 512)) if own else Image.open(world.sky_picture(game, file)).convert("RGB")
            a = (np.asarray(im).astype(np.float32) / 255) ** 2.2 * 2 ** bright
            return core.to_qimage((world.grade(np.clip(a, 0, 1) ** (1 / 2.2), light) * 255).astype(np.uint8))

        self.win.jobs.run_live("sky look", work, self.sky.show_, lambda _e: self.sky.show_(None))

    def _changed(self, kind: str, _path: str) -> None:
        if kind in ("", "world") and not self._loading:
            self.refresh()

    def _keep(self) -> None:
        e = copy.deepcopy(self.e)
        e["light"] = {k: v for k, v in (e.get("light") or {}).items() if abs(v - world.LIGHT[k][3]) > 1e-3}
        e["sky"] = {k: s for k, how in (e.get("sky") or {}).items() if (s := {n: v for n, v in how.items() if v})}
        e["textures"] = {k: f for k, f in (e.get("textures") or {}).items() if f}
        old = self.win.studio.edit("world", "world")
        if any((e.get(k) or {}) != (old.get(k) or {}) for k in ("light", "sky", "textures")):
            self._loading = True
            self.win.studio.put({**e, "label": modkit.EDIT_NAMES["world"]})
            self._loading = False
        self.refresh()

    def _set_light(self, key: str, value: float) -> None:
        if not self._loading:
            self.e.setdefault("light", {})[key] = value
            self._street()

    def _no_light(self) -> None:
        self.e["light"] = {}
        self._keep()

    def _set_sky(self, key: str, value: Any) -> None:
        if not self._loading:
            self.e.setdefault("sky", {}).setdefault(self.place.current(), {})[key] = value
            self._big_sky()

    def _use(self, vmat: str) -> None:
        self._set_sky("from", vmat)
        (self.e.get("textures") or {}).pop(self.place.current(), None)
        self._keep()

    def _pick(self) -> None:
        if f := core.pick_file(self, "Your sky", core.PICTURES):
            self.use_picture(f)

    def use_picture(self, file: str) -> None:
        place = self.place.current()

        def work() -> str:
            modkit.open_picture(file)
            return modkit.keep_import(file)

        def ok(kept: str) -> None:
            self.e.setdefault("textures", {})[place] = kept
            (self.e.get("sky") or {}).get(place, {}).pop("from", None)
            self._keep()

        self.win.jobs.run(("import", "own sky"), work, ok, busy="Reading the picture")

    def _pictures(self, group: str) -> None:
        self.win.show_page("pictures")
        self.win.pages["pictures"].show_group(group)
        self.win.raise_()
        self.win.activateWindow()
