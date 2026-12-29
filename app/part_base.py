"""What the panel for the parts of a model uses: small sums, words, and the step that makes heavy models lighter."""

from __future__ import annotations

import math
import threading
import uuid
from typing import Any

import numpy as np
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication, QHBoxLayout, QListWidget, QPushButton, QWidget

import accessories
import model_swap
import part_edit
from app import mod_core as core
from modkit import ModError


PICTURE_EXT, MODEL_EXT = core.PICTURE_EXT, core.MODEL_EXT
AXES = (("move", 0, "Forward / back", -30, 30, 0.0, " in"), ("move", 1, "Left / right", -30, 30, 0.0, " in"), ("move", 2, "Up / down", -30, 30, 0.0, " in"),
        ("turn", 2, "Turn around", -180, 180, 0.0, "°"), ("turn", 1, "Tip forward / back", -180, 180, 0.0, "°"), ("turn", 0, "Tip sideways", -180, 180, 0.0, "°"),
        ("size", 3, "Size", 0.1, 4, 1.0, "%"), ("size", 1, "Width", 0.1, 4, 1.0, "%"), ("size", 0, "Depth", 0.1, 4, 1.0, "%"), ("size", 2, "Height", 0.1, 4, 1.0, "%"))
NOT_ON_A_MODEL = "Pictures go onto the hero's own parts. Your model already brings its own."
PLAIN = {"move": 0.0, "turn": 0.0, "size": 1.0}
PRINT = (("width", "Picture size", 0.5, 80, 8.0, " in"), ("turn", "Turn", -180, 180, 0.0, "°"), ("tall", "Stretch", 0.2, 5, 1.0, "%"), ("opacity", "Strength", 0, 1, 1.0, "%"),
         ("shade", "Folds and dirt show through", 0, 1, 0.5, "%"))
PRINT_MORE = (("wrap", "Bend around the shape", 0, 2, 1.0, "%"), ("depth", "Reach into folds", 0, 20, 0.0, " in"))
SWING = {"loose": 0.35, "held": "top"}
HOVER, FLASH = (1.0, 1.0, 1.0, 0.16), (1.0, 0.62, 0.18, 0.45)
LIGHTER, LIGHTER_TIP = "Make heavy models lighter", "The game runs better with fewer points. Untick it to keep every point."


class Stop(threading.Event):
    """Set when nobody waits for this job any more."""

    def __init__(self, job: Any) -> None:
        super().__init__()
        self.job = job


class Lighter(QObject):
    """Makes heavy models lighter as a step of a job, and says meanwhile why it takes so long."""

    _slow = Signal(object)

    def __init__(self, win: Any) -> None:
        super().__init__(win)
        self.win = win
        self._stops: dict[Any, threading.Event] = {}
        self._slow.connect(self._tell)
        QApplication.instance().aboutToQuit.connect(model_swap.CLOSING.set)

    def begin(self, key: Any, place: Any = None) -> "Stop":
        """For the job `key` that starts now. An older one for the same `place` (else the same key) stops, as nobody waits for it any more, but not"""
        slot = self.win.jobs._slot
        if old := self._stops.get(place := slot(place or key)):
            old.set()
        self._stops[place] = Stop(slot(key))
        return self._stops[place]

    def run(self, source: Any, e: dict[str, Any], stop: "Stop") -> tuple[int, int] | None:
        """In that job: (points before, points now) of a model that is heavy. After this, everybody else gets it at once."""
        prims = model_swap.shown(source, e)
        if model_swap.heavy(prims, e):
            self._slow.emit(stop.job)
        return model_swap.light(prims, e, stop)[1]

    def _tell(self, job: Any) -> None:
        jobs = self.win.jobs
        if job in jobs._current:
            jobs._busy[job] = "Making the model lighter. This can take a minute or two."
            jobs.busy_changed.emit(jobs.busy_text())


def lighter_words(told: tuple[int, int] | None, more: bool = True) -> str:
    """For the message after a model came in, with a space before it. It has to fit on one line of a small window, so `more` only where little else is said."""
    if not told:
        return ""
    if told[1] > model_swap.MAX_VERTS:
        return f" This model is made of many small pieces, so it could only be brought down to {told[1]:,} points."
    return f" Your model had {told[0]:,} points. It now has {told[1]:,}, so the game stays fast." + (" Its shape, pictures and bones stay the same." if more else "")


def lighter_line(told: tuple[int, int] | None, total: int, e: dict[str, Any]) -> str:
    """What stays to be read beside the model. `total`: the points in its file."""
    if told and not e.get("all_points"):
        return f"Made lighter: {told[0]:,} points before, {told[1]:,} now." + (" It is made of many small pieces, so it can't get lighter." if told[1] > model_swap.MAX_VERTS else "")
    return f"All {total:,} points are kept." if e.get("all_points") and total > model_swap.MAX_VERTS else ""


def may_keep(total: int) -> None:
    """Asked before the switch goes off."""
    if total > model_swap.HARD_VERTS:
        raise ModError(f"This model has {total:,} points, and the game takes {model_swap.HARD_VERTS:,} at most. So it has to be made lighter.")


def new_id() -> str:
    return "p" + uuid.uuid4().hex[:6]


def angles(m: np.ndarray) -> list[float]:
    """The other way round of part_edit.turned."""
    y = math.asin(max(-1.0, min(1.0, -float(m[2, 0]))))
    if abs(m[2, 0]) < 0.9999:
        x, z = math.atan2(m[2, 1], m[2, 2]), math.atan2(m[1, 0], m[0, 0])
    else:
        x, z = 0.0, math.atan2(-m[0, 1], m[1, 1])
    return [round(math.degrees(a), 2) for a in (x, y, z)]


def around(axis: np.ndarray, deg: float) -> np.ndarray:
    x, y, z = axis / max(np.linalg.norm(axis), 1e-9)
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    a = math.radians(deg)
    return np.eye(3) + math.sin(a) * k + (1 - math.cos(a)) * k @ k


def same(a: dict[str, np.ndarray], b: dict[str, np.ndarray]) -> bool:
    return a.keys() == b.keys() and all(np.array_equal(a[k], b[k]) for k in a)


def merged(a: dict[str, np.ndarray], b: dict[str, np.ndarray], add: bool) -> dict[str, np.ndarray]:
    out = {k: m.copy() for k, m in a.items()}
    for k, m in b.items():
        out[k] = (out.get(k, np.zeros(len(m), bool)) | m) if add else (out.get(k, np.zeros(len(m), bool)) & ~m)
    return {k: m for k, m in out.items() if m.any()}


def tidy(p: dict[str, Any]) -> dict[str, Any]:
    """A part without values that change nothing."""
    p = {**p, "color": core.changed_colors(p.get("color"))}
    for box in [p, *([m] if (m := p.get("model")) else [])]:
        for k, plain in PLAIN.items():
            if k in box and (not box[k] or all(abs(x - plain) < 1e-4 for x in box[k])):
                box[k] = None
    if p.get("model"):
        p["model"] = {k: v for k, v in p["model"].items() if v not in (None, [], "") and (v is not False or k == "stiff")}
    if p.get("swing"):
        p["swing"] = {**SWING, **p["swing"]} if p.get("model") or part_edit.is_own(p) else None
    if p.get("prints"):
        for q in p["prints"]:
            for k, plain in (("move", 0.0), ("rot", 0.0), ("size", 1.0)):
                if k in q and (not q[k] or all(abs(x - plain) < 1e-4 for x in q[k])):
                    q[k] = None
        p["prints"] = [{k: v for k, v in q.items() if v is not None} for q in p["prints"]]
    return {k: v for k, v in p.items() if k == "on" and v is False or v not in (None, False, {}, [], "", True) or v is True and k == "hide"}


def summary(p: dict[str, Any]) -> str:
    bits = ["hidden"] * bool(p.get("hide")) + ["moved"] * bool(p.get("move")) + ["turned"] * bool(p.get("turn")) + ["resized"] * bool(p.get("size"))
    bits += ["recoloured"] * bool(p.get("color")) + ["own texture"] * bool(p.get("picture"))
    if n := len(p.get("prints") or []):
        bits.append(f"{n} picture{'s' * (n > 1)}")
    if (m := p.get("model")) and m.get("spot"):
        bits.append(accessories.SPOTS.get(m["spot"], "worn").lower())
    elif m and m.get("exact"):
        bits.append("changed in Blender")
    elif m:
        bits.append(f"{'with' if m.get('add') else 'replaced by'} {core.own_name(m['file'])}")
    bits += ["swings"] * bool(p.get("swing"))
    return ", ".join(bits)


def pair(a: QWidget, b: QWidget) -> QHBoxLayout:
    lay = QHBoxLayout()
    lay.setSpacing(6)
    lay.addWidget(a, 1)
    lay.addWidget(b, 1)
    btns = [x for x in (a, b) if isinstance(x, QPushButton)]
    if tall := max((x.minimumHeight() for x in btns), default=0):
        for x in btns:
            if x.minimumHeight() < tall:
                x.setMinimumHeight(tall)
    return lay


def same_marks(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return a.keys() == b.keys() and all(a[k] is b[k] or a[k] is not True and b[k] is not True and np.array_equal(a[k], b[k]) for k in a)


def _fit(lst: QListWidget, most: int) -> None:
    lst.doItemsLayout()
    high = sum(max(24, lst.sizeHintForRow(i)) for i in range(lst.count()))
    lst.setFixedHeight(min(most, max(24, high) + 6))
