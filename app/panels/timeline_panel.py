"""Source Filmmaker-style timeline: transport bar plus Dope Sheet (F2), Motion Editor (F3) and Graph Editor (F4)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QHBoxLayout, QLabel, QMenu, QPushButton, QSizePolicy, QSpinBox, QStackedWidget, QToolButton, QVBoxLayout, QWidget,
)

from app import full_text
from app import channels as chn
from app.clip_sound import Lane
from app.icons import get_icon
from app.scene_graph import SceneDocument
from app.theme import C

AXIS = [QColor("#e0605a"), QColor("#6cc26a"), QColor("#5f9be8")]
GUTTER = 168
HINTS = {
    "dope": "Drag keys to move · Alt-drag to retime · box-select empty space",
    "motion": "Edits blend across the green range · Shift-drag for a new range",
    "graph": "Drag keys in time and value · Ctrl+wheel zooms values · F fits",
}
RULER = 24
KIND_NAMES = [("Hold", "step"), ("Linear", "linear"), ("Smooth", "smooth"), ("Ease In and Out", "ease"), ("Like the Rest of the Clip", "")]
TOOLS = [("Start the Clip Here", "start"), ("End the Clip Here", "end"), ("Change the Clip's Length", "length"), ("Add a Pause Here", "pause"), ("Cut Out Frames After Here", "cut")]
SOUND_TOOLS = [("Begin at the Playhead", "sound_here"), ("Begin With the Clip", "sound_start"), ("Use Another Sound", "sound"), ("Remove the Sound", "sound_off")]


def draw_key(p: QPainter, kind: str, x: float, y: float, rx: float, ry: float) -> None:
    """Block: smooth or held, diamond: straight line, round: ease."""
    if kind == "linear":
        p.drawPolygon(QPolygonF([QPointF(x, y - ry), QPointF(x + rx * 1.2, y), QPointF(x, y + ry), QPointF(x - rx * 1.2, y)]))
    elif kind == "ease":
        p.drawEllipse(QPointF(x, y), rx, min(ry, max(rx, 2.0)))
    else:
        p.drawRect(QRectF(x - rx, y - ry, rx * 2, ry * 2))


class TimeCanvas(QWidget):
    """Shared time axis: ruler, playhead scrubbing, zoom (wheel) and pan (middle mouse)."""

    frame_changed = Signal(int)
    selection_changed = Signal()
    edit_started = Signal(str)
    keys_edited = Signal()
    view_moved = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.scene: SceneDocument | None = None
        self.frame = 0.0
        self.total = 72
        self.x0 = -2.0
        self.ppf = 8.0
        self.auto_fit = True
        self.controls: list[tuple[str, str]] = []
        self.sel: set[chn.KeyRef] = set()
        self.rev = -1
        self._mode: str | None = None
        self._press = QPointF()
        self._press_state: Any = None
        self._drag: chn.KeyDrag | None = None
        self._marquee: QRectF | None = None
        self._cache: QPixmap | None = None
        self._cache_key: Any = None
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setMinimumHeight(110)


    def fx(self, f: float) -> float:
        return GUTTER + (f - self.x0) * self.ppf

    def xf(self, x: float) -> float:
        return self.x0 + (x - GUTTER) / self.ppf

    def fit(self) -> None:
        self.auto_fit = True
        w = max(50, self.width() - GUTTER - 24)
        self.ppf = max(0.4, w / max(1, self.total))
        self.x0 = -8.0 / self.ppf
        self.invalidate()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.auto_fit:
            self.fit()

    def invalidate(self) -> None:
        self._cache_key = None
        self.update()
        self.view_moved.emit()

    def every_key(self) -> set[chn.KeyRef]:
        """All keys of the rows or curves that are shown."""
        return set()

    def select_all(self) -> None:
        self.sel = self.every_key()
        self.selection_changed.emit()
        self.invalidate()

    def set_state(self, scene: SceneDocument, controls: list[tuple[str, str]], frame: float, rev: int) -> None:
        total = scene.total_frames()
        refit = total != self.total
        changed = scene is not self.scene or rev != self.rev or controls != self.controls or refit
        self.scene, self.controls, self.frame, self.rev, self.total = scene, controls, frame, rev, total
        if refit:
            self.fit()
        if changed:
            self.controls_changed()
            self._cache_key = None
        if self.isVisible():
            self.update()

    def controls_changed(self) -> None:
        pass

    def loop(self) -> float | None:
        return self.scene.loop_length() if self.scene else None


    def paintEvent(self, _e) -> None:  # noqa: N802
        key = (self.width(), self.height(), self.x0, self.ppf, self.rev, self.view_key(), frozenset(self.sel) if len(self.sel) < 4000 else len(self.sel))
        if self._cache is None or key != self._cache_key:
            dpr = self.devicePixelRatioF()
            self._cache = QPixmap(int(self.width() * dpr), int(self.height() * dpr))
            self._cache.setDevicePixelRatio(dpr)
            self._cache.fill(QColor(C["list"]))
            p = QPainter(self._cache)
            self._draw_grid(p)
            if self.scene:
                self.draw_content(p)
            self._draw_ruler(p)
            p.end()
            self._cache_key = key
        p = QPainter(self)
        p.drawPixmap(0, 0, self._cache)
        self.draw_overlay(p)
        if self._marquee is not None:
            p.setPen(QPen(QColor(C["accent"]), 1, Qt.PenStyle.DashLine))
            p.setBrush(QColor(240, 180, 60, 28))
            p.drawRect(self._marquee)
        x = self.fx(self.frame)
        if x >= GUTTER - 1:
            p.setPen(QPen(QColor(C["playhead"]), 1.4))
            p.drawLine(QPointF(x, RULER - 6), QPointF(x, self.height()))
            txt = str(int(round(self.frame)))
            p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            w = p.fontMetrics().horizontalAdvance(txt) + 12
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(C["playhead"]))
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.drawRoundedRect(QRectF(x - w / 2, 3, w, 16), 3, 3)
            p.setPen(QColor("#10200f"))
            p.drawText(QRectF(x - w / 2, 3, w, 16), Qt.AlignmentFlag.AlignCenter, txt)
        p.end()

    def view_key(self) -> Any:
        return None

    def _tick(self) -> int:
        return next((s for s in (1, 2, 5, 10, 15, 30, 60, 150, 300) if s * self.ppf >= 46), 600)

    def _draw_grid(self, p: QPainter) -> None:
        h = self.height()
        a, b = self.fx(0), self.fx(self.total)
        p.fillRect(QRectF(max(GUTTER, a), RULER, max(0, b - max(GUTTER, a)), h - RULER), QColor(C["track"]))
        step = self._tick()
        f = max(0, int(self.xf(GUTTER) // step) * step)
        while self.fx(f) < self.width():
            x = self.fx(f)
            if x >= GUTTER:
                p.setPen(QColor(C["grid"]))
                p.drawLine(QPointF(x, RULER), QPointF(x, h))
            f += step

    def _draw_ruler(self, p: QPainter) -> None:
        p.fillRect(QRectF(0, 0, self.width(), RULER), QColor(C["header"]))
        p.setFont(QFont("Segoe UI", 7.5))
        step = self._tick()
        small = max(1, step // 5)
        f = max(0, int(self.xf(GUTTER) // small) * small)
        while self.fx(f) < self.width():
            x = self.fx(f)
            if x >= GUTTER:
                major = f % step == 0
                p.setPen(QColor(C["dim"] if f <= self.total else C["faint"]))
                p.drawLine(QPointF(x, RULER - (7 if major else 3)), QPointF(x, RULER))
                if major:
                    p.drawText(QRectF(x + 3, 2, 60, 14), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, str(f))
            f += small
        p.setPen(QColor(C["edge"]))
        p.drawLine(0, RULER, self.width(), RULER)
        p.drawLine(GUTTER, 0, GUTTER, self.height())

    def draw_content(self, p: QPainter) -> None:
        pass

    def draw_overlay(self, p: QPainter) -> None:
        pass


    def wheelEvent(self, e) -> None:  # noqa: N802
        d = e.angleDelta().y() or e.angleDelta().x()
        self.auto_fit = False
        if e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self.x0 -= d / 120 * 60 / self.ppf
        elif e.position().x() < GUTTER or e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.wheel_y(d / 120, e.position().y())
        else:
            f = self.xf(e.position().x())
            self.ppf = min(80.0, max(0.4, self.ppf * (1.18 ** (d / 120))))
            self.x0 = f - (e.position().x() - GUTTER) / self.ppf
        self.invalidate()

    def wheel_y(self, steps: float, y: float) -> None:
        pass

    def mousePressEvent(self, e) -> None:  # noqa: N802
        pos = e.position()
        self._press = pos
        if e.button() == Qt.MouseButton.MiddleButton:
            self._mode, self._press_state = "pan", (self.x0, self.pan_y_state())
            return
        if e.button() == Qt.MouseButton.LeftButton and pos.y() <= RULER and pos.x() >= GUTTER:
            self._mode = "scrub"
            self._scrub(pos.x())
            return
        self.press(e)

    def _scrub(self, x: float) -> None:
        self.frame_changed.emit(int(round(min(self.total, max(0, self.xf(x))))))

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        pos = e.position()
        if self._mode == "pan":
            self.auto_fit = False
            self.x0 = self._press_state[0] - (pos.x() - self._press.x()) / self.ppf
            self.pan_y(self._press_state[1], pos.y() - self._press.y())
            self.invalidate()
        elif self._mode == "scrub":
            self._scrub(pos.x())
        elif self._mode == "marquee":
            self._marquee = QRectF(self._press, pos).normalized()
            self.update()
        else:
            self.move(e)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        mode, self._mode = self._mode, None
        if mode == "marquee":
            r, self._marquee = self._marquee, None
            hits = self.keys_in(r) if r is not None and (r.width() > 3 or r.height() > 3) else set()
            add = e.modifiers() & (Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier)
            self.sel = (self.sel | hits) if add else hits
            self.selection_changed.emit()
            self.invalidate()
        elif mode == "keys":
            self._drag = None
            self.keys_edited.emit()
        elif mode:
            self.release(mode)

    def _select_on_press(self, hits: set[chn.KeyRef], e) -> None:
        add = e.modifiers() & (Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier)
        if add:
            self.sel = self.sel - hits if hits <= self.sel else self.sel | hits
        elif not hits <= self.sel:
            self.sel = set(hits)
        self.selection_changed.emit()
        self._mode, self._drag = "keys?", None
        self.invalidate()

    def _begin_key_drag(self, pos: QPointF) -> bool:
        """Start moving keys once the mouse has really moved."""
        if self._mode == "keys?" and (pos - self._press).manhattanLength() > 4 and self.sel and self.scene:
            self.edit_started.emit("Move Keys")
            self._drag = chn.KeyDrag(self.scene, self.sel)
            self._mode = "keys"
        return self._mode == "keys" and self._drag is not None

    def press(self, e) -> None: ...
    def move(self, e) -> None: ...
    def release(self, mode: str) -> None: ...
    def keys_in(self, _r: QRectF) -> set[chn.KeyRef]: return set()
    def pan_y_state(self) -> Any: return None
    def pan_y(self, _state: Any, _dy: float) -> None: ...


class DopeSheet(TimeCanvas):
    """Key blocks per control. Drag to move, box-select, Alt-drag to scale time around the playhead."""

    ROW = 19
    control_clicked = Signal(str, str)
    menu_requested = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.scroll = 0.0
        self.all_controls = False
        self.rows: list[tuple[str, list[tuple[str, str]]]] = []

    def view_key(self) -> Any:
        return (self.scroll, self.all_controls, len(self.rows))

    def controls_changed(self) -> None:
        self.rows = []
        if not self.scene:
            return
        everything = [(o.uid, ch) for o in self.scene.objects for ch, _k in chn.channels(o.tracks)]
        shown = [c for c in self.controls if (o := self.scene.get_object(c[0])) and chn.get_keys(o.tracks, c[1])]
        self.rows.append(("Selected Controls" if shown and not self.all_controls else "All Keys", shown if shown and not self.all_controls else everything))
        many = len(self.scene.objects) > 1
        for uid, ch in (everything if self.all_controls or not shown else shown):
            o = self.scene.get_object(uid)
            prefix = f"{o.name}: " if many and ch.startswith("obj_") else ""
            self.rows.append((prefix + chn.label(ch), [(uid, ch)]))
        alive = {(u, c, int(k["frame"])) for u, c in {(u, c) for u, c, _f in self.sel} if (o := self.scene.get_object(u)) for k in chn.get_keys(o.tracks, c)}
        self.sel &= alive
        self._clamp()

    def _clamp(self) -> None:
        self.scroll = max(0.0, min(self.scroll, max(0.0, len(self.rows) * self.ROW - (self.height() - RULER) + 6)))

    def _row_y(self, i: int) -> float:
        return RULER + (i * self.ROW if i == 0 else i * self.ROW - self.scroll)

    def _row_frames(self, i: int) -> dict[int, set[chn.KeyRef]]:
        out: dict[int, set[chn.KeyRef]] = {}
        for uid, ch in self.rows[i][1]:
            o = self.scene.get_object(uid)
            for k in chn.get_keys(o.tracks, ch) if o else []:
                f = int(k["frame"])
                out.setdefault(f, set()).add((uid, ch, f))
        return out

    def every_key(self) -> set[chn.KeyRef]:
        return {(u, c, int(k["frame"])) for u, c in self.rows[0][1] if (o := self.scene.get_object(u)) for k in chn.get_keys(o.tracks, c)} if self.rows else set()

    def _kinds(self, i: int) -> dict[int, str]:
        """How the motion goes on after each key of a row; "" where its controls differ."""
        out: dict[int, str] = {}
        for uid, ch in self.rows[i][1]:
            o = self.scene.get_object(uid)
            for k in chn.get_keys(o.tracks, ch) if o and chn.is_curve(ch) else []:
                f, kind = int(k["frame"]), chn.kind_of(k, self.scene.interpolation)
                out[f] = kind if out.get(f, kind) == kind else ""
        return out

    def draw_content(self, p: QPainter) -> None:
        font = QFont("Segoe UI", 8.5)
        half = min(4.6, max(1.2, self.ppf * 0.45))
        order = list(range(1, len(self.rows))) + [0]
        for i in order:
            y = self._row_y(i)
            if y > self.height() or (i and y < RULER + 2):
                continue
            name = self.rows[i][0]
            p.fillRect(QRectF(0, y, GUTTER, self.ROW), QColor(C["header"] if i == 0 else C["panel"] if i % 2 else C["panel2"]))
            p.fillRect(QRectF(GUTTER, y, self.width(), self.ROW), QColor(255, 255, 255, 16 if i == 0 else 5 if i % 2 else 0) if i else QColor("#33373a"))
            p.setPen(QColor(C["text"] if i == 0 else C["dim"]))
            p.setFont(full_text.squeezed(font, name, GUTTER - 14))
            p.drawText(QRectF(8, y, GUTTER - 12, self.ROW), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, name)
            p.setPen(Qt.PenStyle.NoPen)
            cy = y + self.ROW / 2
            kinds, frames = self._kinds(i), self._row_frames(i)
            order_f = sorted(frames)
            for f, after in zip(order_f, [*order_f[1:], None]):
                refs = frames[f]
                x = self.fx(f)
                if kinds.get(f) == "step" and after is not None and self.fx(after) > GUTTER and x < self.width():
                    p.fillRect(QRectF(max(GUTTER, x), cy - 1.5, self.fx(after) - max(GUTTER, x), 3), QColor("#7f8890"))
                if not GUTTER - 4 <= x <= self.width() + 4:
                    continue
                on = bool(refs & self.sel) if len(refs) < 400 else not refs.isdisjoint(self.sel)
                p.setBrush(QColor(C["accent"] if on else "#c9ced4" if i == 0 else "#9fa9b3"))
                draw_key(p, kinds.get(f, ""), x, cy, half, 5)
        if len(self.rows) <= 1 and not self.rows[0][1]:
            p.setPen(QColor(C["dim"]))
            p.drawText(QRectF(GUTTER, RULER, self.width() - GUTTER, self.height() - RULER), Qt.AlignmentFlag.AlignCenter,
                       "No keys yet. Pose the hero in the viewport to add some.")

    def wheel_y(self, steps: float, y: float) -> None:
        self.scroll -= steps * self.ROW * 3
        self._clamp()

    def wheelEvent(self, e) -> None:  # noqa: N802
        super().wheelEvent(e)

    def pan_y_state(self) -> Any:
        return self.scroll

    def pan_y(self, state: Any, dy: float) -> None:
        self.scroll = state - dy
        self._clamp()

    def _row_at(self, y: float) -> int | None:
        if y < RULER:
            return None
        if y < RULER + self.ROW:
            return 0
        i = int((y - RULER + self.scroll) // self.ROW)
        return i if 1 <= i < len(self.rows) else None

    def _hit(self, pos: QPointF) -> set[chn.KeyRef]:
        i = self._row_at(pos.y())
        if i is None:
            return set()
        frames = self._row_frames(i)
        tol = max(5.0, self.ppf * 0.5)
        best = min(frames, key=lambda f: abs(self.fx(f) - pos.x()), default=None)
        return frames[best] if best is not None and abs(self.fx(best) - pos.x()) <= tol else set()

    def press(self, e) -> None:
        pos = e.position()
        if pos.x() < GUTTER:
            i = self._row_at(pos.y())
            if i and e.button() == Qt.MouseButton.LeftButton:
                self.control_clicked.emit(*self.rows[i][1][0])
            return
        hits = self._hit(pos)
        if e.button() == Qt.MouseButton.RightButton:
            if hits and not hits <= self.sel:
                self.sel = hits
                self.invalidate()
            self.menu_requested.emit(e.globalPosition().toPoint())
        elif hits:
            self._select_on_press(hits, e)
        else:
            self._mode = "marquee"

    def move(self, e) -> None:
        pos = e.position()
        if not self._begin_key_drag(pos):
            if self._mode is None:
                self.setCursor(Qt.CursorShape.SizeHorCursor if pos.x() > GUTTER and self._hit(pos) else Qt.CursorShape.ArrowCursor)
            return
        if e.modifiers() & Qt.KeyboardModifier.AltModifier:
            pivot = int(round(self.frame))
            base = self.xf(self._press.x()) - pivot
            s = (self.xf(pos.x()) - pivot) / base if abs(base) > 0.5 else 1.0
            self.sel = self._drag.apply(scale=max(0.05, s), pivot=pivot)
        else:
            self.sel = self._drag.apply(int(round((pos.x() - self._press.x()) / self.ppf)))
        self.keys_edited.emit()

    def keys_in(self, r: QRectF) -> set[chn.KeyRef]:
        out: set[chn.KeyRef] = set()
        for i in range(len(self.rows)):
            y = self._row_y(i) + self.ROW / 2
            if r.top() <= y <= r.bottom() and (i == 0 or y > RULER + self.ROW):
                for f, refs in self._row_frames(i).items():
                    if r.left() <= self.fx(f) <= r.right():
                        out |= refs
        return out


class GraphEditor(TimeCanvas):
    """Value curves of the selected controls. Drag keys in time and value; Shift locks to one direction."""

    menu_requested = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.vmid, self.vspan = 0.0, 90.0
        self.autofit = True
        self._curves: list[tuple[str, str, int, np.ndarray, np.ndarray]] = []
        self._points: list[tuple[chn.KeyRef, int, float]] = []
        self.sel_comp: set[tuple[chn.KeyRef, int]] = set()
        self.empty_hint = "Select a control in the Animation Set Editor or the viewport to see its curves."

    def view_key(self) -> Any:
        return (self.vmid, self.vspan, frozenset(self.sel_comp))

    def vy(self, v: float) -> float:
        h = self.height() - RULER
        return RULER + h * 0.5 - (v - self.vmid) / self.vspan * h

    def controls_changed(self) -> None:
        self._curves, self._points = [], []
        if not self.scene:
            return
        even = np.linspace(0, self.total, min(900, self.total * 3 + 1))
        for uid, ch in self.controls[:8]:
            o = self.scene.get_object(uid)
            frames = [int(k["frame"]) for k in chn.get_keys(o.tracks, ch)] if o else []

            x = np.unique(np.concatenate([even, np.array([f for f in frames if 0 <= f <= self.total], float), np.array([f - 0.001 for f in frames if 0 < f <= self.total], float)]))
            v = chn.sample(o.tracks, ch, x, self.scene.interpolation, self.loop()) if o else None
            if v is None:
                continue
            for c in range(v.shape[1]):
                self._curves.append((uid, ch, c, x, v[:, c]))
                for f, val in zip(frames, np.interp(frames, x, v[:, c])):
                    self._points.append(((uid, ch, f), c, float(val)))
        live = {(r, c) for r, c, _v in self._points}
        self.sel_comp &= live
        self.sel = {r for r, _c in self.sel_comp}
        if self.autofit and self._mode is None:
            self.fit_values()

    def fit_values(self) -> None:
        if self._curves:
            lo = min(float(v.min()) for *_a, v in self._curves)
            hi = max(float(v.max()) for *_a, v in self._curves)
            self.vmid, self.vspan = (lo + hi) / 2, max(hi - lo, 1.0 if hi - lo < 1 and self._curves[0][1].startswith("expr") else 6.0) * 1.25
        self.invalidate()

    def draw_content(self, p: QPainter) -> None:
        p.setFont(QFont("Segoe UI", 7.5))
        raw = self.vspan / 6
        mag = 10 ** math.floor(math.log10(max(raw, 1e-6)))
        step = next(m * mag for m in (1, 2, 5, 10) if m * mag >= raw)
        v = math.floor((self.vmid - self.vspan / 2) / step) * step
        while v < self.vmid + self.vspan / 2:
            y = self.vy(v)
            if y > RULER + 4:
                p.setPen(QColor("#565b5f" if abs(v) < 1e-9 else C["grid"]))
                p.drawLine(QPointF(GUTTER, y), QPointF(self.width(), y))
                p.setPen(QColor(C["dim"]))
                p.drawText(QRectF(GUTTER - 52, y - 8, 46, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{v:g}")
            v += step
        p.save()
        p.setClipRect(QRectF(GUTTER, RULER, self.width(), self.height()))
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.draw_curves(p)
        p.restore()
        names: list[str] = []
        for uid, ch, *_r in self._curves:
            if chn.label(ch) not in names:
                names.append(chn.label(ch))
        p.setFont(QFont("Segoe UI", 8.5))
        for i, n in enumerate(names):
            p.setPen(QColor(C["text"]))
            p.setFont(full_text.squeezed(QFont("Segoe UI", 8.5), n, GUTTER - 64))
            p.drawText(QRectF(8, RULER + 4 + i * 17, GUTTER - 62, 16), Qt.AlignmentFlag.AlignVCenter, n)
        if not self._curves:
            p.setPen(QColor(C["dim"]))
            p.drawText(QRectF(GUTTER, RULER, self.width() - GUTTER, self.height() - RULER), Qt.AlignmentFlag.AlignCenter, self.empty_hint)

    def _color(self, ch: str, c: int) -> QColor:
        return QColor(C["accent"]) if ch.startswith("expr:") else AXIS[c % 3]

    def draw_curves(self, p: QPainter, faint: bool = False) -> None:
        for _uid, ch, c, x, v in self._curves:
            col = QColor(self._color(ch, c))
            col.setAlpha(110 if faint else 235)
            p.setPen(QPen(col, 1.6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPolyline(QPolygonF([QPointF(self.fx(a), self.vy(b)) for a, b in zip(x.tolist(), v.tolist())]))
        if faint:
            return
        r = 3.4 if self.ppf > 4 else 2.0
        kinds = {(u, ch, int(k["frame"])): chn.kind_of(k, self.scene.interpolation) for u, ch in {(u, ch) for u, ch, *_r in self._curves}
                 for k in chn.get_keys(self.scene.get_object(u).tracks, ch)}
        for ref, c, val in self._points:
            on = (ref, c) in self.sel_comp
            p.setPen(QPen(QColor("#1c1e20"), 0.8))
            p.setBrush(QColor("#ffffff") if on else self._color(ref[1], c))
            rr = r + 1.4 if on else r
            draw_key(p, kinds.get(ref, ""), self.fx(ref[2]), self.vy(val), rr, rr)

    def every_key(self) -> set[chn.KeyRef]:
        self.sel_comp = {(ref, c) for ref, c, _v in self._points}
        return {ref for ref, _c in self.sel_comp}

    def wheel_y(self, steps: float, y: float) -> None:
        self.autofit = False
        self.vspan = min(2000.0, max(0.05, self.vspan * 1.18 ** (-steps)))

    def pan_y_state(self) -> Any:
        return self.vmid

    def pan_y(self, state: Any, dy: float) -> None:
        if abs(dy) > 3:
            self.autofit = False
        self.vmid = state + dy / max(1, self.height() - RULER) * self.vspan

    def _near(self, pos: QPointF) -> tuple[chn.KeyRef, int] | None:
        best, bd = None, 8.0
        for ref, c, val in self._points:
            d = max(abs(self.fx(ref[2]) - pos.x()), abs(self.vy(val) - pos.y()))
            if d < bd:
                best, bd = (ref, c), d
        return best

    def press(self, e) -> None:
        if e.position().x() < GUTTER:
            return
        hit = self._near(e.position())
        if e.button() == Qt.MouseButton.RightButton:
            if hit and hit not in self.sel_comp:
                self.sel_comp, self.sel = {hit}, {hit[0]}
                self.invalidate()
            self.menu_requested.emit(e.globalPosition().toPoint())
            return
        if hit:
            if e.modifiers() & (Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier):
                self.sel_comp ^= {hit}
            elif hit not in self.sel_comp:
                self.sel_comp = {hit}
            self.sel = {r for r, _c in self.sel_comp}
            self._mode = "keys?"
            self.selection_changed.emit()
            self.invalidate()
        else:
            self._mode = "marquee"

    def move(self, e) -> None:
        pos = e.position()
        if not self._begin_key_drag(pos):
            return
        dx, dy = pos.x() - self._press.x(), pos.y() - self._press.y()
        if e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            dx, dy = (dx, 0.0) if abs(dx) > abs(dy) else (0.0, dy)
        dv = -dy / max(1, self.height() - RULER) * self.vspan
        comps = getattr(self, "_drag_comps", None)
        if comps is None or comps[0] is not self._drag:
            comps = self._drag_comps = (self._drag, set(self.sel_comp))
        df = max(int(round(dx / self.ppf)), -self._drag.first)
        amounts: dict[chn.KeyRef, dict[int, float]] = {}
        for ref, c in comps[1]:
            amounts.setdefault(ref, {})[c] = dv
        self.sel = self._drag.apply(df, amounts)
        self.sel_comp = {((u, ch, f + df), c) for (u, ch, f), c in comps[1]}
        self.keys_edited.emit()

    def keys_in(self, r: QRectF) -> set[chn.KeyRef]:
        hits = {(ref, c) for ref, c, v in self._points if r.contains(QPointF(self.fx(ref[2]), self.vy(v)))}
        self.sel_comp = hits
        return {ref for ref, _c in hits}


class MotionEditor(GraphEditor):
    """Time selection with falloff. Poses and preset sliders blend into everything inside it."""

    time_selection_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ts = chn.TimeSelection(0, 6, 14, 20)

    def draw_curves(self, p: QPainter, faint: bool = False) -> None:
        super().draw_curves(p, True)

    def draw_overlay(self, p: QPainter) -> None:
        p.save()
        p.setClipRect(QRectF(GUTTER, 0, self.width(), self.height()))
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        h = self.height()
        a, b, c, d = (self.fx(v) for v in (self.ts.a, self.ts.b, self.ts.c, self.ts.d))
        top, bot = RULER + 6, h - 2
        path = QPainterPath(QPointF(a, bot))
        if b > a:
            path.cubicTo(QPointF(a + (b - a) * 0.45, bot), QPointF(a + (b - a) * 0.55, top), QPointF(b, top))
        else:
            path.lineTo(b, top)
        path.lineTo(c, top)
        if d > c:
            path.cubicTo(QPointF(c + (d - c) * 0.45, top), QPointF(c + (d - c) * 0.55, bot), QPointF(d, bot))
        else:
            path.lineTo(d, bot)
        p.setPen(QPen(QColor(122, 200, 118, 220), 1.4))
        p.setBrush(QColor(96, 178, 92, 58))
        p.drawPath(path)
        p.setPen(QPen(QColor(150, 225, 146), 1.6))
        for x in (b, c):
            p.drawLine(QPointF(x, top), QPointF(x, bot))
        p.setPen(QPen(QColor(150, 225, 146, 150), 1.2, Qt.PenStyle.DashLine))
        for x in (a, d):
            p.drawLine(QPointF(x, RULER), QPointF(x, bot))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#a6e3a2"))
        for x, y in ((a, bot - 8), (b, top + 6), (c, top + 6), (d, bot - 8)):
            p.drawEllipse(QPointF(x, y), 4.5, 4.5)
        p.restore()

    def _handle(self, x: float) -> str | None:
        vals = {"b": self.fx(self.ts.b), "c": self.fx(self.ts.c), "a": self.fx(self.ts.a), "d": self.fx(self.ts.d)}
        k = min(vals, key=lambda n: abs(vals[n] - x))
        if abs(vals[k] - x) < 7:
            return k
        return "body" if vals["a"] < x < vals["d"] else None

    def press(self, e) -> None:
        x = e.position().x()
        if x < GUTTER or e.button() != Qt.MouseButton.LeftButton:
            return
        hnd = self._handle(x)
        if e.modifiers() & Qt.KeyboardModifier.ShiftModifier or hnd is None:
            f = self.xf(x)
            self._press_state = ("new", f, self.ts.b - self.ts.a, self.ts.d - self.ts.c)
            self._mode = "ts"
        else:
            self._press_state = (hnd, self.xf(x), self.ts.a, self.ts.b, self.ts.c, self.ts.d)
            self._mode = "ts"

    def move(self, e) -> None:
        x = e.position().x()
        if self._mode != "ts":
            hnd = self._handle(x) if x > GUTTER else None
            self.setCursor({None: Qt.CursorShape.CrossCursor if x > GUTTER else Qt.CursorShape.ArrowCursor, "body": Qt.CursorShape.OpenHandCursor}.get(hnd, Qt.CursorShape.SizeHorCursor))
            return
        f, st, t = self.xf(x), self._press_state, self.ts
        if st[0] == "new":
            lo, hi = sorted((round(st[1]), round(f)))
            t.b, t.c = lo, hi
            t.a, t.d = lo - st[2], hi + st[3]
        else:
            df = round(f - st[1])
            t.a, t.b, t.c, t.d = st[2:]
            if st[0] == "body":
                t.shift(df)
            elif st[0] == "b":
                t.b = min(t.b + df, t.c); t.a = t.b - (st[3] - st[2])
            elif st[0] == "c":
                t.c = max(t.c + df, t.b); t.d = t.c + (st[5] - st[4])
            elif st[0] == "a":
                t.a = min(t.a + df, t.b)
            else:
                t.d = max(t.d + df, t.c)
        self.update()
        self.time_selection_changed.emit()

    def follow(self, frame: int) -> None:
        """Keep the selection around the playhead when the playhead leaves it."""
        t = self.ts
        if not t.b <= frame <= t.c:
            t.shift(frame - round((t.b + t.c) / 2))
            self.update()
            self.time_selection_changed.emit()


class _HintLabel(QLabel):
    """Shown when there is room for all of it; the tabs carry the same hint in their tooltips."""

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setPen(self.palette().color(self.foregroundRole()))
        if self.fontMetrics().horizontalAdvance(self.text()) <= self.width():
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())


class TimelinePanel(QWidget):
    play_toggled = Signal()
    stop_clicked = Signal()
    frame_changed = Signal(int)
    prev_key_clicked = Signal()
    next_key_clicked = Signal()
    autokey_toggled = Signal(bool)
    key_selected_clicked = Signal()
    key_all_clicked = Signal()
    loop_toggled = Signal(bool)
    speed_changed = Signal(float)
    frames_changed = Signal(int)
    fps_changed = Signal(int)
    interpolation_changed = Signal(str)
    mode_changed = Signal(str)
    edit_started = Signal(str)
    keys_edited = Signal()
    delete_keys_requested = Signal()
    copy_keys_requested = Signal()
    paste_keys_requested = Signal()
    control_clicked = Signal(str, str)
    kind_requested = Signal(str)
    tool_requested = Signal(str)
    volume_requested = Signal(float)

    MODES = [("dope", "Dope Sheet", "F2"), ("motion", "Motion Editor", "F3"), ("graph", "Graph Editor", "F4")]

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        bar = QWidget(objectName="TransportBar")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(6, 3, 6, 3)
        lay.setSpacing(2)

        self.mode, self._simple = "dope", False
        self._mode_btns: dict[str, QToolButton] = {}
        for key, text, sc in self.MODES:
            b = QToolButton(text=text, checkable=True, objectName="ModeTab")
            b.setToolTip(f"{text} ({sc})\n{HINTS[key]}")
            b.clicked.connect(lambda _=False, k=key: self.set_mode(k))
            lay.addWidget(b)
            self._mode_btns[key] = b
        self.chk_all = QCheckBox("All controls")
        self.chk_all.setToolTip("List every keyed control instead of only the selected ones")
        self.chk_all.toggled.connect(self._on_all)
        lay.addSpacing(6)
        lay.addWidget(self.chk_all)
        self.lbl_hint = _HintLabel(objectName="Dim")
        self.lbl_hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        lay.addWidget(self.lbl_hint, 1)

        def tool(icon: str, tip: str, sig, color: str = C["text"]) -> QToolButton:
            b = QToolButton()
            b.setIcon(get_icon(icon, color))
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False: sig.emit())
            lay.addWidget(b)
            return b

        tool("first", "Go to start (Home)", self.stop_clicked)
        tool("prev_key", "Previous key (Ctrl+Left)", self.prev_key_clicked)
        self.btn_play = tool("play", "Play / Pause (Space)", self.play_toggled, C["accent"])
        tool("next_key", "Next key (Ctrl+Right)", self.next_key_clicked)
        self.btn_loop = QToolButton(checkable=True)
        self.btn_loop.setIcon(get_icon("loop", C["text"]))
        self.btn_loop.setToolTip("Looping taunt: curves join up from the last frame to the first")
        self.btn_loop.toggled.connect(self.loop_toggled)
        lay.addWidget(self.btn_loop)
        self.btn_auto = QPushButton("Auto Key", checkable=True, objectName="RecordBtn")
        self.btn_auto.setIcon(get_icon("record", "#e06a6a"))
        self.btn_auto.setToolTip("On: posing sets keys straight away. Off: a pose is a preview until you press Set Key (I).")
        self.btn_auto.toggled.connect(self.autokey_toggled)
        lay.addWidget(self.btn_auto)
        b_key = QPushButton("Set Key")
        b_key.setToolTip("Key the selected controls (I)")
        b_key.clicked.connect(lambda: self.key_selected_clicked.emit())
        lay.addWidget(b_key)
        b_all = QPushButton("Key Pose")
        b_all.setToolTip("Key the whole body at this frame (Shift+I)")
        b_all.clicked.connect(lambda: self.key_all_clicked.emit())
        lay.addWidget(b_all)
        lay.addSpacing(12)

        self.lbl_time = QLabel("0.00s")
        self.lbl_time.setMinimumWidth(52)
        lay.addWidget(self.lbl_time)
        lay.addWidget(QLabel("Frames", objectName="Dim"))
        self.sp_frames = QSpinBox(minimum=2, maximum=3000)
        self.sp_frames.setKeyboardTracking(False)
        self.sp_frames.valueChanged.connect(self.frames_changed)
        lay.addWidget(self.sp_frames)
        fps = QLabel("FPS", objectName="Dim")
        lay.addWidget(fps)
        self.sp_fps = QSpinBox(minimum=10, maximum=60)
        self.sp_fps.setKeyboardTracking(False)
        self.sp_fps.valueChanged.connect(self.fps_changed)
        lay.addWidget(self.sp_fps)
        speed = QLabel("Speed", objectName="Dim")
        lay.addWidget(speed)
        self.sp_speed = QDoubleSpinBox(minimum=0.1, maximum=2.0, singleStep=0.1, decimals=1, value=1.0)
        self.sp_speed.setToolTip("Playback speed in the editor only")
        self.sp_speed.valueChanged.connect(self.speed_changed)
        lay.addWidget(self.sp_speed)
        for sp in (self.sp_frames, self.sp_fps, self.sp_speed):
            sp.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
            sp.setFixedWidth(46)
        self.cmb_interp = QComboBox()
        for key, text in (("smooth", "Smooth"), ("linear", "Linear"), ("ease", "Ease In and Out"), ("step", "Hold")):
            self.cmb_interp.addItem(text, key)
        self.cmb_interp.setToolTip("How motion flows between keys. Right-click keys in the timeline to choose it for them alone.")
        self.sp_frames.setToolTip("Where the clip ends. Keys stay where they are; to make the motion slower or faster, use Timeline > Change the Clip's Length.")
        self.cmb_interp.currentIndexChanged.connect(lambda _i: self.interpolation_changed.emit(self.cmb_interp.currentData()))
        lay.addWidget(self.cmb_interp)
        self._advanced = [*self._mode_btns.values(), self.chk_all, fps, self.sp_fps, speed, self.sp_speed, self.cmb_interp]
        root.addWidget(bar)

        self.lane = Lane(lambda: self.view, GUTTER)
        self.dope, self.motion, self.graph = DopeSheet(), MotionEditor(), GraphEditor()
        self.stack = QStackedWidget()
        for v in (self.dope, self.motion, self.graph):
            self.stack.addWidget(v)
            v.frame_changed.connect(self.frame_changed)
            v.edit_started.connect(self.edit_started)
            v.keys_edited.connect(self.keys_edited)
            v.view_moved.connect(lambda: self.lane.update())
        self.dope.menu_requested.connect(self._menu)
        self.graph.menu_requested.connect(self._menu)
        self.dope.control_clicked.connect(self.control_clicked)
        root.addWidget(self.stack, 1)
        root.addWidget(self.lane)
        self.lane.menu_requested.connect(self._sound_menu)
        self.set_mode("dope")

    def simple(self, on: bool) -> None:
        """The plain timeline with Play and keys, or everything."""
        for w in self._advanced:
            w.setVisible(not on)
        self._simple = on
        self.set_mode("dope" if on else self.mode)

    @property
    def view(self) -> TimeCanvas:
        return self.stack.currentWidget()

    @property
    def selected_keys(self) -> set[chn.KeyRef]:
        return set() if self.mode == "motion" else self.view.sel

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        for k, b in self._mode_btns.items():
            b.setChecked(k == mode)
        old = self.view
        self.stack.setCurrentIndex([k for k, *_x in self.MODES].index(mode))
        if old is not self.view:
            self.view.x0, self.view.ppf, self.view.auto_fit = old.x0, old.ppf, old.auto_fit
        self.chk_all.setVisible(mode == "dope" and not self._simple)
        self.lbl_hint.setText(HINTS[mode])
        self.lbl_hint.setToolTip(self.lbl_hint.text())
        self.view.invalidate()
        self.mode_changed.emit(mode)

    def _on_all(self, on: bool) -> None:
        self.dope.all_controls = on
        self.dope.controls_changed()
        self.dope.invalidate()

    def _menu(self, pos) -> None:
        m = QMenu(self)
        has = bool(self.selected_keys)
        for text, sig, on in (("Copy Keys\tCtrl+C", self.copy_keys_requested, has), ("Paste Keys at Playhead\tCtrl+V", self.paste_keys_requested, True),
                              ("Delete Keys\tDel", self.delete_keys_requested, has)):
            a = m.addAction(text, lambda s=sig: s.emit())
            a.setEnabled(on)
        self.fill_kinds(m.addMenu("After These Keys")).setEnabled(has)
        m.addSeparator()
        for text, key in TOOLS:
            m.addAction(text, lambda k=key: self.tool_requested.emit(k))
        m.addSeparator()
        m.addAction("Select All Keys\tCtrl+A", self.select_all)
        m.addAction("Fit View\tF", self.fit)
        m.exec(pos)

    def fill_kinds(self, m: QMenu) -> QMenu:
        """The choices for the selected keys, ticked where all of them agree."""
        def refresh() -> None:
            m.clear()
            sel = self.selected_keys
            scene = self.view.scene
            now = {k.get("i", "") for u, c in {(u, c) for u, c, _f in sel} if (o := scene.get_object(u)) and chn.is_curve(c)
                   for k in chn.get_keys(o.tracks, c) if (u, c, int(k["frame"])) in sel} if scene and sel else set()
            for text, kind in KIND_NAMES:
                a = m.addAction(text, lambda k=kind: self.kind_requested.emit(k))
                a.setCheckable(True)
                a.setChecked(now == {kind})
                a.setEnabled(bool(now))

        m.aboutToShow.connect(refresh)
        refresh()
        return m

    def _sound_menu(self, pos) -> None:
        m = QMenu(self)
        now = round(float((self.lane.scene.audio or {}).get("volume", 0.9)) * 100)
        vol = m.addMenu("Volume")
        for n in sorted({10, 25, 40, 50, 60, 75, 90, 100, now}):
            a = vol.addAction(f"{n}%", lambda n=n: self.volume_requested.emit(n / 100))
            a.setCheckable(True)
            a.setChecked(n == now)
        for text, key in SOUND_TOOLS:
            m.addAction(text, lambda k=key: self.tool_requested.emit(k))
        m.exec(pos)

    def select_all(self) -> None:
        if self.mode != "motion":
            self.view.select_all()

    def fit(self) -> None:
        self.view.fit()
        if isinstance(self.view, GraphEditor):
            self.view.autofit = True
            self.view.fit_values()

    def set_state(self, scene: SceneDocument, controls: list[tuple[str, str]], frame: float, playing: bool, autokey: bool, rev: int) -> None:
        for v in (self.dope, self.motion, self.graph):
            if v is self.view:
                v.set_state(scene, controls, frame, rev)
        self.lane.set_scene(scene)
        if self.mode == "motion" and not playing:
            self.motion.follow(int(round(frame)))
        self.btn_play.setIcon(get_icon("pause" if playing else "play", C["accent"]))
        self.lbl_time.setText(f"{frame / max(1, scene.fps):.2f}s")
        if playing:
            return
        for w, val in ((self.sp_frames, scene.total_frames()), (self.sp_fps, scene.fps), (self.sp_speed, scene.playback_speed)):
            if w.value() != val and not w.hasFocus():
                w.blockSignals(True); w.setValue(val); w.blockSignals(False)
        for b, on in ((self.btn_loop, scene.looping), (self.btn_auto, autokey)):
            b.blockSignals(True); b.setChecked(on); b.blockSignals(False)
        i = self.cmb_interp.findData(scene.interpolation)
        self.cmb_interp.blockSignals(True); self.cmb_interp.setCurrentIndex(max(0, i)); self.cmb_interp.blockSignals(False)
