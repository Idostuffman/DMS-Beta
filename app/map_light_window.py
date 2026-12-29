"""Light of the map: the light that is built into the Sandbox and the Hideout. It is for this PC and not part of any mod."""

from __future__ import annotations

import copy
import json
import os
import re
import threading
from pathlib import Path
from typing import Any, Callable

import numpy as np
from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import QColorDialog, QDialog, QHBoxLayout, QProgressBar, QVBoxLayout, QWidget

import modkit
import sandbox
from app import mod_core as core
from app.hud_window import head
from app.mod_widgets import Percent, button, label, open_size, row, scroll
from app.mod_window_base import GOOD
from app.theme import C
from app.widgets import SegmentedToggle
from app.world_window import GAME, Picture
from modkit import ModError
from tools import blender_link, map_light, stage
from tools import taunt_studio_pipeline as pipe

PARTS = {"walls": ("Walls and floor", "The built-in light on them, and in the fog. A colour does not make it brighter or darker."),
         "heroes": ("Heroes and things", "The built-in light on heroes and on all that can move."),
         "sky": ("Sky", "What you see above the houses. It does not light the houses."),
         "sun": ("Sun", "Its own colour. Shadows that are built into the map don't turn with it.")}
NOT_IN = {"sandbox": "sun", "hideout": "sky"}
WHITE = [1.0, 1.0, 1.0]
SIZE = 600, 375


def _kept() -> Path:
    return core.LAST_PROJECT.with_name("map_light.json")


def shown(settings: dict[str, Any]) -> dict[str, Any]:
    """Without the part that does nothing in this place: the window doesn't offer it, so it must not count either."""
    s = map_light.check(settings)
    hidden = NOT_IN[s["place"]]
    s.pop(hidden, None)
    return {**map_light.defaults(s["place"]), **s}


def same_light(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """These settings give the same map. White, grey and black are the same colour here."""
    a, b = shown(a), shown(b)
    return a["place"] == b["place"] and a.get("sun") == b.get("sun") and all(a.get(k) == b.get(k) for k in ("lamps", "things", "things_of")) and map_light.preview_gains(a) == map_light.preview_gains(b)


def load() -> dict[str, dict[str, Any]]:
    """{place: settings}, only what was kept and can be read."""
    try:
        got = json.loads(_kept().read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    out = {}
    for p in map_light.PLACES:
        try:
            if isinstance(got, dict) and p in got and (s := map_light.check(got[p]))["place"] == p:
                out[p] = shown(s)
        except ModError:
            pass
    return out


def keep(settings: dict[str, dict[str, Any]]) -> None:
    """Without the waits of modkit.save_bytes, because the window stands still meanwhile; the next change tries again anyway."""
    f = _kept()
    tmp = f.with_name(f"{f.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(settings, indent=1), encoding="utf-8")
        os.replace(tmp, f)
    finally:
        tmp.unlink(missing_ok=True)


def light_now(game: Any, place: str) -> dict[str, Any]:
    """What is set for a place: kept on this PC, else what our map in the game has, else as in the game."""
    if place in (kept := load()):
        return kept[place]
    there = map_light.state(game)[place]["settings"]
    return shown(there) if there else map_light.defaults(place)


def _wraps(path: str) -> str:
    """A long path that may go on in the next line after each folder."""
    return re.sub(r"([\\/])", "\\1\u200b", path)


def outdated(state: dict[str, dict[str, Any]]) -> str:
    """Said when the studio starts. "" when nothing of ours is out of date."""
    old = [f"the {map_light.PLACES[p][0]}" for p, s in state.items() if s["state"] == "old"]
    return f"Your light in {' and '.join(old)} no longer fits this Deadlock. Press Map, then \"Light of the map\", to make it again or take it out." if old else ""


def _box(o: np.ndarray, d: np.ndarray, lo: Any, hi: Any) -> tuple[np.ndarray, np.ndarray]:
    """How far each ray goes until it meets the box, and which way the box faces there."""
    with np.errstate(divide="ignore", invalid="ignore"):
        a, b = (np.asarray(lo) - o) / d, (np.asarray(hi) - o) / d
    near, far = np.nan_to_num(np.minimum(a, b), nan=-1e9), np.nan_to_num(np.maximum(a, b), nan=1e9)
    t, side = near.max(-1), near.argmax(-1)
    n = np.eye(3)[side] * -np.sign(np.take_along_axis(np.broadcast_to(d, near.shape), side[..., None], -1))
    return np.where((t < far.min(-1)) & (t > 1e-3), t, np.inf), n


def _egg(o: np.ndarray, d: np.ndarray, at: Any, r: Any) -> tuple[np.ndarray, np.ndarray]:
    """The same for a ball, or one that is longer in one direction."""
    p, q = (o - np.asarray(at)) / r, d / r
    a, b, c = (q * q).sum(-1), (p * q).sum(-1), (p * p).sum(-1) - 1
    root = b * b - a * c
    t = np.where(root > 0, (-b - np.sqrt(np.maximum(root, 0))) / a, np.inf)
    t = np.where(t > 1e-3, t, np.inf)
    n = (p + np.where(np.isfinite(t), t, 0)[..., None] * q) / r
    return t, n / np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-9)


THINGS = ((_box, (6.0, -1.2, 0), (7.0, 9, 3.6), (.50, .34, .27), "walls"), (_box, (4.4, 1.9, 0), (5.4, 2.9, 1.0), (.48, .37, .22), "heroes"),
          (_egg, (3.6, -.35, .95), (.36, .36, .98), (.55, .53, .50), "heroes"), (_egg, (3.6, -.35, 2.1), (.27, .27, .31), (.62, .50, .42), "heroes"))


class Scene:
    """All that stays the same when only the light changes."""

    def __init__(self, w: int = SIZE[0], h: int = SIZE[1]) -> None:
        y, z = np.meshgrid(1 - 2 * (np.arange(w) + .5) / w, (1 - 2 * (np.arange(h) + .5) / h) * h / w)
        d = np.stack([np.full_like(y, 1.35), y, z - .12], -1).reshape(-1, 3)
        eye = np.array([-1.2, .8, 1.9])
        with np.errstate(divide="ignore"):
            far = np.where(d[:, 2] < 0, -eye[2] / d[:, 2], np.inf)
        self.shape = (h, w, 3)
        self.normal, self.paint = np.tile([0.0, 0, 1], (len(d), 1)), np.tile([.40, .40, .42], (len(d), 1))
        self.thing = np.zeros(len(d), bool)
        for hit, a, b, paint, part in THINGS:
            t, n = hit(eye, d, a, b)
            m = t < far
            far[m], self.normal[m], self.paint[m], self.thing[m] = t[m], n[m], paint, part == "heroes"
        self.sky = ~np.isfinite(far)
        self.at = eye + np.where(self.sky, 0, far)[:, None] * d + self.normal * 2e-3
        self.up = np.linspace(1, 0, h).repeat(w)[:, None].astype(np.float32)
        self.normal, self.paint, self.at = (x.astype(np.float32) for x in (self.normal, self.paint, self.at))

    def draw(self, gains: dict[str, list[float]], color: Any, strength: float, turn: float, height: float) -> np.ndarray:
        """`turn`: 0 is straight ahead, 90 on the left."""
        a, b = np.radians(turn), np.radians(height)
        to = np.array([np.cos(b) * np.cos(a), np.cos(b) * np.sin(a), np.sin(b)], np.float32)
        sun = np.maximum(self.normal @ to, 0) * ~self.sky
        lit = sun > 0
        for hit, lo, hi, _paint, _part in THINGS:
            lit[lit] = ~np.isfinite(hit(self.at[lit], to, lo, hi)[0])
        room = np.where(self.thing[:, None], gains["heroes"], gains["walls"]).astype(np.float32) * np.array([.20, .23, .30], np.float32) * (.75 + .25 * self.normal[:, 2:])
        x = self.paint * (room + (sun * lit)[:, None] * (stage.linear(color) * strength * 1.5).astype(np.float32))
        x = np.where(self.sky[:, None], np.array([.06, .085, .14], np.float32) * np.asarray(gains.get("sky", WHITE), np.float32) * (1 + self.up), x)
        x = 1 - np.exp(-1.9 * x)
        x = np.where(x <= .0031308, x * 12.92, 1.055 * np.maximum(x, 1e-9) ** (1 / 2.4) - .055)
        return (x * 255 + .5).astype(np.uint8).reshape(self.shape)


class MapLightWindow(QDialog):
    said = Signal(str)

    def __init__(self, win: Any) -> None:
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Light of the map")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.setMinimumSize(960, 520)
        open_size(self, 1180, 760)
        self.game: Any = None
        self.settings = {p: map_light.defaults(p) for p in map_light.PLACES}
        self.settings.update(kept := load())
        self._mine = set(kept)
        self.suns: dict[str, dict[str, Any] | None] = dict.fromkeys(map_light.PLACES)
        self.why: dict[str, str] = {}
        self.state: dict[str, dict[str, Any]] = {}
        self.stop: threading.Event | None = None
        self.before: dict[str, dict[str, Any]] = {}
        self.picking: dict[str, Any] | None = None
        self._scene: Scene | None = None
        self._unkept = ""

        root = QHBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(12)
        left = QVBoxLayout()
        left.setSpacing(6)
        self.place = SegmentedToggle([(k, name, None) for k, (name, _m) in map_light.PLACES.items()])
        self.place.changed.connect(lambda _k: self._show())
        left.addLayout(row(self.place))
        self.pic = Picture((480, 200))
        left.addWidget(self.pic, 1)
        left.addWidget(label("Only a rough picture with a wall, a box and a figure, not the real map. The game looks different.", dim=True))
        self.lbl_state = label("")
        left.addWidget(self.lbl_state)
        self.lbl_work = label("", dim=True)
        self.bar = QProgressBar(textVisible=False)
        self.bar.setRange(0, 0)
        self.bar.setFixedSize(110, 8)
        self.bar.setStyleSheet(f"QProgressBar {{ background: {C['list']}; border: none; }} QProgressBar::chunk {{ background: {C['accent']}; }}")
        self.b_stop = button("Stop", self._stop, "Nothing in Deadlock is changed then")
        left.addLayout(row(self.lbl_work, self.bar, self.b_stop, stretch=0))
        self.b_put = button("Put into Deadlock", self.put, primary=True)
        self.b_try = button("Try it in Deadlock", self.try_, "Puts the light in and starts the Sandbox, together with the mod you have open")
        self.b_try.setMinimumHeight(34)
        self.b_out = button("Take out of Deadlock", self.take_out, "The game's own light again. Your settings here stay.")
        self.b_out.setMinimumHeight(34)
        left.addLayout(row(self.b_put, self.b_try, self.b_out))
        root.addLayout(left, 1)

        side = QWidget()
        col = QVBoxLayout(side)
        col.setContentsMargins(0, 0, 8, 0)
        col.setSpacing(5)
        col.addWidget(label("This changes only the Sandbox and the Hideout on this PC. It is not part of the mod you share, and the map of real matches stays as it is."))
        self.sliders: dict[tuple[str, str], Percent] = {}
        self.b_color, self.b_game, self.areas = {}, {}, {}
        outer = col
        for part, (title, text) in PARTS.items():
            self.areas[part] = area = QWidget()
            col = QVBoxLayout(area)
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(5)
            outer.addWidget(area)
            col.addWidget(head(title))
            col.addWidget(label(text, dim=True))
            self._slider(col, part, "strength", Percent("Strength", 0, map_light.MOST, 1))
            if part == "sun":
                self._slider(col, part, "turn", Percent("Direction", -180, 180, 0, "°", 0))
                self._slider(col, part, "height", Percent("Height", 0, 90, 45, "°", 0))
            self.b_color[part] = button("Colour", lambda p=part: self._pick(p))
            self.b_color[part].setIconSize(QSize(14, 14))
            self.b_game[part] = button(GAME, lambda p=part: self._as_game(p))
            col.addLayout(row(self.b_color[part], self.b_game[part]))
        col = outer
        self.lamps = QWidget()
        inner = QVBoxLayout(self.lamps)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(5)
        inner.addWidget(head("Lamps"))
        self.lbl_lamps = label("")
        inner.addWidget(self.lbl_lamps)
        inner.addLayout(row(button(GAME, self._no_lamps, "All lamps get the game's own light again")))
        col.addWidget(self.lamps)
        self.things = QWidget()
        inner = QVBoxLayout(self.things)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(5)
        inner.addWidget(head("Moved things"))
        self.lbl_things = label("")
        inner.addWidget(self.lbl_things)
        inner.addLayout(row(button(GAME, self._no_things, "All things of the map are back in their place")))
        col.addWidget(self.things)
        self.lbl_sun = label("")
        self.lbl_sun.setStyleSheet(f"color: {C['accent']};")
        col.addWidget(self.lbl_sun)
        col.addWidget(label("The strength for walls and floor does not touch the few lamps that shine live. They can be changed one by one in Blender. Reflections and the snow stay as they are.", dim=True))
        col.addStretch(1)
        area = scroll(side)
        area.setFixedWidth(400)
        root.addWidget(area)
        self.said.connect(self._say)
        win.tester.said.connect(lambda t: self._say(f"{t}. This can take a minute."))
        win.tester.done.connect(lambda _h, failed: self._say("" if failed else "The Sandbox is open. Close Deadlock before you change the light again."))
        self._load()

    def _slider(self, col: QVBoxLayout, part: str, key: str, s: Percent) -> None:
        self.sliders[part, key] = s
        s.value_changed.connect(lambda v: self._set(part, key, v))
        s.edit_finished.connect(self._keep)
        col.addWidget(s)


    def _load(self) -> None:
        """The game's own suns, and what is in the game now."""
        game = self.win.game

        def work() -> tuple[dict[str, dict[str, Any] | None], dict[str, str]]:
            suns, why = {}, {}
            for p in map_light.PLACES:
                try:
                    suns[p] = map_light.sun(game, p)
                except ModError as exc:
                    suns[p], why[p] = None, str(exc).replace("\n", " ")
            return suns, why

        def ok(got: tuple[dict[str, dict[str, Any] | None], dict[str, str]]) -> None:
            self.game = game
            self.suns, self.why = got
            self._look()

        self.win.jobs.run("map light sun", work, ok, busy="Looking at the maps")
        self._show()

    def _look(self) -> None:
        game = self.win.game
        if not game or self.stop:
            return

        def ok(state: dict[str, dict[str, Any]]) -> None:
            self.state = state
            for p, s in state.items():
                if s["settings"] and p not in self._mine:
                    self.settings[p] = shown(s["settings"])
                    if p in self.before:
                        self.before[p] = copy.deepcopy(self.settings[p])
            self._show()

        self.win.jobs.run("map light state", lambda: map_light.state(game), ok, lambda _e: None)

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow() and self.game:
            self._look()


    def now(self) -> dict[str, Any]:
        return self.settings[self.place.current()]

    def _value(self, part: str, key: str) -> Any:
        """As set, or as in the game."""
        e = self.now().get(part) or {}
        own = self.suns[self.place.current()] if part == "sun" else None
        return e.get(key, (own or {"strength": 1.0, "color": WHITE, "turn": 0.0, "height": 45.0})[key])

    def _set(self, part: str, key: str, value: Any) -> None:
        place, s = self.place.current(), self.now()
        own = self.suns[place] if part == "sun" else {"strength": 1.0, "color": WHITE}
        if own is None:
            return
        e = s.setdefault(part, {})
        same = max(abs(a - b) for a, b in zip(value, own["color"])) < .003 if key == "color" else abs(value - own[key]) < (.005 if key == "strength" else .5)
        if part == "sun" and same:
            e.pop(key, None)
        else:
            e[key] = copy.copy(own[key]) if same else [round(x, 3) for x in value] if key == "color" else round(value, 2)
        if part == "sun" and not e:
            s.pop("sun")
        self._mine.add(place)
        self._show()

    def _keep(self) -> bool:
        try:
            keep({p: map_light.check(s) for p, s in self.settings.items() if p in self._mine})
            if self._unkept and self.lbl_work.text() == self._unkept:
                self._say("")
            self._unkept = ""
            return True
        except OSError as exc:
            self._unkept = f"These settings could not be kept for the next time. Is map_light.json write-protected, or is the disk full? ({exc.strerror})"
            self._say(self._unkept)
            return False

    def _remember(self, place: str) -> bool:
        """What is shown came from the map in the game; it stays also when that one goes."""
        if place not in self._mine or self._unkept:
            new = place not in self._mine
            self._mine.add(place)
            if not self._keep():
                if new:
                    self._mine.discard(place)
                return False
        return True

    def _as_game(self, part: str) -> None:
        self.now().pop("sun", None) if part == "sun" else self.now().update({part: map_light.defaults(self.place.current())[part]})
        self._mine.add(self.place.current())
        self._keep()
        self._show()

    def _no_lamps(self) -> None:
        self.now().pop("lamps", None)
        self._mine.add(self.place.current())
        self._keep()
        self._show()

    def _no_things(self) -> None:
        for k in ("things", "things_of"):
            self.now().pop(k, None)
        self._mine.add(self.place.current())
        self._keep()
        self._show()

    def _pick(self, part: str) -> None:
        place = self.now()["place"]
        self.picking = {"place": place, "part": part, "was": copy.deepcopy(self.now().get(part))}
        d = QColorDialog(QColor.fromRgbF(*self._value(part, "color")), self)
        d.setWindowTitle(f"{PARTS[part][0]}: colour of the light")
        d.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog)
        d.currentColorChanged.connect(lambda c: self._set(part, "color", [c.redF(), c.greenF(), c.blueF()]))
        good = d.exec()
        was, self.picking = self.picking["was"], None
        if not good:
            self.settings[place].pop(part, None)
            if was is not None:
                self.settings[place][part] = was
        self._keep()
        self._show()


    def _show(self) -> None:
        place = self.place.current()
        name, s, sun = map_light.PLACES[place][0], self.now(), self.suns[place]
        for part, area in self.areas.items():
            area.setVisible(NOT_IN[place] != part)
        for (part, key), w in self.sliders.items():
            if part == "sun" and sun:
                w.default = sun[key]
            w.setValue(self._value(part, key))
        for part in PARTS:
            px = QPixmap(14, 14)
            px.fill(QColor.fromRgbF(*self._value(part, "color")))
            self.b_color[part].setIcon(QIcon(px))
            self.b_game[part].setEnabled(bool(s.get("sun")) if part == "sun" else s[part] != map_light.defaults(place)[part])
        for w in (self.b_color["sun"], *(w for (part, _k), w in self.sliders.items() if part == "sun")):
            w.setEnabled(bool(sun))
        n = len(s.get("lamps") or {})
        self.lamps.setVisible(bool(n))
        self.lbl_lamps.setText(f"{n} lamp{' is' if n == 1 else 's are'} changed. This was set in Blender, in the Deadlock panel, and can be changed there.")
        n = len(s.get("things") or {})
        self.things.setVisible(bool(n))
        self.lbl_things.setText(f"{n} thing{' is' if n == 1 else 's are'} moved, changed or gone. This was set in Blender, in the Deadlock panel, and can be changed there.")
        self.lbl_sun.setText(self.why.get(place, ""))
        self.lbl_sun.setVisible(place in self.why and NOT_IN[place] != "sun")

        there, text, color = self.state.get(place) or {"state": "", "settings": None}, "", C["dim"]
        how, plain = there["state"], map_light.unchanged(s)
        if how == "none":
            text = f"In Deadlock now: the {name} with the game's own light."
        elif how == "busy":
            text, color = f"Another program has the map of the {name} open just now.", C["accent"]
        elif how == "other":
            text, color = f"Another mod has put its own map for the {name} into Deadlock, so the studio leaves it alone. This is the file: {_wraps(there['file'])}", C["accent"]
        elif how == "old":
            text, color = f"Your light in the {name} no longer fits: Steam has updated the map since, or the file is damaged. " + ("Take it out." if plain else "Make it again, or take it out."), C["accent"]
        elif how == "ours" and not self.win._loads:
            text, color = "Your light is there, but Deadlock does not load mods yet. Start Deadlock Mod Manager once, it turns that on.", C["accent"]
        elif how == "ours" and same_light(there["settings"], s):
            text, color = f"In Deadlock now: the {name} with this light." + (" To see it, start Deadlock and open the Hideout." if place == "hideout" else ""), GOOD
        elif how == "ours":
            text, color = f"In Deadlock now: the {name} with your light, but without your latest changes." + (" Take it out to have the game's own light again." if plain else ""), C["accent"]
        self.lbl_state.setText(text)
        self.lbl_state.setStyleSheet(f"color: {color};")
        busy = self.stop is not None
        self.b_put.setText("Make it again" if how == "old" else "Put into Deadlock")
        self.b_put.setEnabled(not busy and not plain and how in ("none", "ours", "old"))
        self.b_put.setToolTip("Nothing is changed yet. White, grey and black don't colour the light; use Strength to make it darker." if plain else f"Makes a copy of the {name}'s map with this light. The game's own file is not touched.")
        self.b_try.setVisible(place == "sandbox")
        self.b_try.setEnabled(not busy and how in ("none", "ours", "old"))
        self.b_out.setEnabled(not busy and how in ("ours", "old"))
        self.bar.setVisible(busy)
        self.b_stop.setVisible(busy)
        self._draw()

    def _draw(self) -> None:
        place, s = self.place.current(), self.now()
        own = self.suns[place]
        sun = [self._value("sun", k) for k in ("color", "strength", "turn", "height")]
        sun[2] += 130 - (own["turn"] if own else 0)

        s, dark = copy.deepcopy(s), NOT_IN[place] == "sun"
        if dark:
            sun[1] = 0.0

        def work() -> Any:
            if self._scene is None:
                self._scene = Scene()
            gains = map_light.preview_gains(s)
            if dark:
                gains.update({p: [2.5 * x for x in gains[p]] for p in ("walls", "heroes")})
            return core.to_qimage(self._scene.draw(gains, *sun))

        self.win.jobs.run_live("map light picture", work, self.pic.show_, lambda _e: None)

    def _say(self, text: str) -> None:
        self.lbl_work.setText(text)


    def _stop(self) -> None:
        if self.stop:
            self.stop.set()
            self._say("Stopping")

    def _closed(self, then: Callable[[], None]) -> None:
        """Goes on once Deadlock is closed: it keeps its maps open."""
        def ok(got: tuple[bool, bool]) -> None:
            running, from_test = got
            if not running:
                then()
                return
            a = core.ask(self, "Deadlock is open", "Deadlock keeps its maps open while it runs. " + ("It is still open from your last test." if from_test else "Close the game first."),
                         [*([("close", "Close Deadlock and go on")] if from_test else []), ("again", "I closed it, go on")])
            if a == "close":
                self.win._close_game(then)
            elif a:
                self._closed(then)

        def look() -> tuple[bool, bool]:
            running = modkit.deadlock_running()
            return running, running and self.win.tester.is_ours()

        if not self.stop and not self.win.tester.busy():
            self.win.jobs.run("map light check", look, ok)
        elif not self.stop:
            raise ModError("Deadlock is just starting. Wait until it is there, or press Stop Waiting in the main window.")

    def _work(self, fn: Callable[[threading.Event], Any], busy: str, done: Callable[[], None], failed: Callable[[BaseException], None] | None = None) -> None:
        """`failed`: somebody else tells the user why it didn't work."""
        if self.stop:
            return
        self.stop = stop = threading.Event()

        def over() -> None:
            self.stop = None
            self._show()
            self._look()

        def ok(_got: Any) -> None:
            over()
            done()

        def fail(exc: BaseException) -> None:
            over()
            stopped = isinstance(exc, blender_link.Stopped)
            self._say("Stopped. Nothing was changed in Deadlock." if stopped else "That didn't work. Nothing was changed in Deadlock.")
            if failed:
                failed(exc)
            elif not stopped:
                self.win.error(exc)

        self._say(busy)
        self.win.jobs.run("map light", lambda: fn(stop), ok, fail, busy=busy)
        self._show()

    def put(self, then: Callable[[], None] | None = None) -> None:
        game, s = self.win.game, copy.deepcopy(self.now())
        name = map_light.PLACES[s["place"]][0]
        self._remember(s["place"])

        def done() -> None:
            text = f"The {name} has your light now." if not map_light.unchanged(s) else f"The {name} has the game's own light again."
            self._say(text)
            self.win.say(text)
            if then:
                then()

        self._closed(lambda: self._work(lambda stop: map_light.put_in(game, s, self.said.emit, stop), f"Changing the light of the {name}", done))

    def take_out(self) -> None:
        game, place = self.win.game, self.place.current()
        name = map_light.PLACES[place][0]
        if not self._remember(place):
            raise ModError("Your settings could not be saved, so the light stays in Deadlock.\nIs map_light.json write-protected, or is the disk full?")
        self._closed(lambda: self._work(lambda _stop: map_light.take_out(game, place, self.said.emit), f"Taking the light out of the {name}", lambda: self.win.say(f"The {name} has the game's own light again.")))


    def _free(self) -> None:
        if self.stop:
            raise ModError("The studio is changing the light of a map just now. Try again when it is done.")
        if self.win.tester.busy():
            raise ModError("Deadlock is just starting. Wait until it is there and close it, then try again.")

    def from_blender(self, settings: dict[str, Any], start: bool, log: Callable[[str], None], done: Callable[[str], None], failed: Callable[[BaseException], None]) -> None:
        """Puts this light into the game. Once it is there, it is what this window shows and keeps, whatever was set here before. Only what is changed here while it is put in stays on top of it."""
        self._free()
        game, s = self.win.game, shown(settings)
        place, name = s["place"], map_light.PLACES[s["place"]][0]
        self.before = {place: copy.deepcopy(self.settings[place])}

        def tell(text: str) -> None:
            self.said.emit(text)
            log(text)

        def work(stop: threading.Event) -> None:
            if modkit.deadlock_running():
                raise ModError("Deadlock is open and keeps its maps open. Close it, then try again.")
            if not (start and self._fits(map_light.state(game)[place], s)):
                map_light.put_in(game, s, tell, stop)

        def over() -> None:
            before, now, new = self.before.pop(place), self.settings[place], copy.deepcopy(s)
            for part in {*before, *now} - {"place"}:
                if now.get(part) != before.get(part):
                    new.pop(part, None)
                    if part in now:
                        new[part] = now[part]
            if self.picking and self.picking["place"] == place:
                self.picking["was"] = copy.deepcopy(s.get(self.picking["part"]))
            self.settings[place] = new
            self._mine.add(place)
            kept = self._keep()
            self._show()
            text = f"The {name} has the game's own light again." if map_light.unchanged(s) else f"The {name} has your light now."
            if kept:
                self._say(f"The {name} has the light from Blender now. What you changed here meanwhile is not in it yet: put it in once more." if not same_light(new, s)
                          else text if same_light(before, s) else f"{text} This window shows the light from Blender now.")
            self.win.say(text)
            if start:
                done(f"{text} The studio starts the Sandbox.")
                self._start()
            else:
                done(text + (" Start Deadlock to see it." if place == "sandbox" else " Start Deadlock and open the Hideout to see it."))
        self._work(work, f"Changing the light of the {name}", over, failed)

    def out_for_blender(self, place: str, done: Callable[[str], None], failed: Callable[[BaseException], None]) -> None:
        self._free()
        game, name, found = self.win.game, map_light.PLACES[place][0], []

        def work(_stop: threading.Event) -> None:
            there = map_light.state(game)[place]
            if there["state"] == "other":
                raise ModError(f"The map of the {name} in Deadlock is from another mod, so the studio leaves it alone.")
            if there["settings"] and place not in (kept := load()):
                try:
                    keep({**kept, place: shown(there["settings"])})
                except OSError:
                    raise ModError("The settings could not be saved, so the light stays in Deadlock. Is map_light.json write-protected, or is the disk full?") from None
            found.extend(map_light.take_out(game, place, self.said.emit))

        def over() -> None:
            if place not in self._mine and place in (kept := load()):
                self.settings[place] = kept[place]
                self._mine.add(place)
                self._show()
            text = f"The {name} has the game's own light again." if found else f"Nothing to take out: the {name} already has the game's own light."
            self._say(text)
            self.win.say(text)
            done(text)
        self._work(work, f"Taking the light out of the {name}", over, failed)

    @staticmethod
    def _fits(there: dict[str, Any], s: dict[str, Any]) -> bool:
        """The game has this light already."""
        return there.get("state") == "ours" and same_light(there["settings"], s) or there.get("state") == "none" and map_light.unchanged(s)

    def try_(self) -> None:
        self._start() if self._fits(self.state.get("sandbox") or {}, self.now()) else self.put(self._start)

    def _start(self) -> None:
        """With the mod that is open, as its own test does it; without one only a hero is picked."""
        win = self.win
        p = win.studio.project
        if not pipe.check_paths_health(pipe.load_manifest())["csdk_ok"]:
            win.need(["csdk"], self._start)
        elif any(e.get("on", True) for e in win.studio.edits) or p.get("include_taunts"):
            win.test_in_game()
        else:
            sandbox.steam_exe(win.game)
            hero = win.test_hero()
            self._closed(lambda: win._start_test(hero or {}, bool(hero)))
