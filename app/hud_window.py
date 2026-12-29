"""Menus and HUD: the game's own screen, whose parts can be dragged, resized, recoloured and hidden, and the interface's colours and fonts."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import numpy as np
from PIL import ImageFilter
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import QCheckBox, QColorDialog, QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QVBoxLayout, QWidget

import hud
import modkit
from modkit import ModError
from app import full_text, hud_files
from app import mod_core as core
from app.mod_widgets import Percent, button, label, open_size, row, scroll
from app.theme import C

W, H = 1920, 1080
STREET = Path(__file__).parent / "pictures" / "street.jpg"
FILL, LOW, FRAME, NUMBER = "#ffefd7", "#ffefd7", "#142304", "#ffefd7"


def head(text: str) -> QLabel:
    lbl = label(text)
    lbl.setStyleSheet("font-weight: 600; margin-top: 10px;")
    return lbl


def same_keys(window: QDialog, win: Any) -> None:
    """The main window's keys count only while it is in front."""
    for keys, fn in (("Ctrl+Z", win.undo), ("Ctrl+Y", win.redo), ("Ctrl+Shift+Z", win.redo), ("Ctrl+S", win.save)):
        QShortcut(QKeySequence(keys), window).activated.connect(fn)


def clean(e: dict[str, Any]) -> dict[str, Any]:
    """Without anything that is as in the game."""
    e = copy.deepcopy(e)
    e["screen"] = {k: v for k, how in (e.get("screen") or {}).items() if (v := {n: x for n, x in how.items() if x != hud.FULL[n]})}
    for k in ("health", "colors", "fonts", "font_files", "cross"):
        e[k] = {n: x for n, x in (e.get(k) or {}).items() if x not in ("", None)}
    if not str(e.get("css") or "").strip():
        e.pop("css", None)
    if not e.get("css_file"):
        e.pop("css_file", None)
    if not e.get("file"):
        e["cross"] = {k: v for k, v in e["cross"].items() if k in ("hit", "crit")}
    return e


class WindowsFontDialog(QDialog):
    """Pick an installed Windows font and preview it before importing."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Pick a Windows font")
        self.setMinimumSize(460, 480)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(8)
        self.search = QLineEdit(placeholderText="Search Windows fonts...")
        self.search.textChanged.connect(self._filter)
        lay.addWidget(self.search)
        self.list = QListWidget()
        self.list.currentItemChanged.connect(self._preview)
        self.list.itemDoubleClicked.connect(lambda _it: self.accept())
        lay.addWidget(self.list, 1)
        self.sample = label("Deadlock 12345 — The quick brown fox")
        self.sample.setStyleSheet(f"padding: 10px; border: 1px solid {C['edge']}; border-radius: 4px; background: {C['list']};")
        self.sample.setMinimumHeight(46)
        lay.addWidget(self.sample)
        self.b_ok = button("Import font", self.accept, primary=True)
        self.b_ok.setEnabled(False)
        lay.addLayout(row(self.b_ok, button("Cancel", self.reject)))
        self._all = hud.windows_fonts()
        self._filter("")

    def _filter(self, text: str) -> None:
        q = text.strip().lower()
        self.list.clear()
        for fam, path in self._all:
            if not q or q in fam.lower():
                it = QListWidgetItem(fam, self.list)
                it.setData(Qt.ItemDataRole.UserRole, str(path))
                it.setData(Qt.ItemDataRole.UserRole + 1, fam)
        if self.list.count():
            self.list.setCurrentRow(0)
        self.b_ok.setEnabled(bool(self.list.count()))

    def _preview(self, it: QListWidgetItem | None) -> None:
        self.b_ok.setEnabled(it is not None)
        if it is None:
            self.sample.setFont(self.font())
            return
        fam = str(it.data(Qt.ItemDataRole.UserRole + 1) or "")
        path = Path(str(it.data(Qt.ItemDataRole.UserRole) or ""))
        names = hud_files.register_font(path, alias=fam) if path.is_file() else []
        f = QFont(names[0] if names else fam, 13)
        self.sample.setFont(f)

    def selected_path(self) -> str:
        it = self.list.currentItem()
        return str(it.data(Qt.ItemDataRole.UserRole) or "") if it else ""


class CssEditorDialog(QDialog):
    """Edit custom Panorama CSS rules for hud.css."""

    def __init__(self, css: str, parent: QWidget | None = None, on_import: Any = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Custom Panorama CSS")
        self.setMinimumSize(560, 420)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(8)
        lay.addWidget(label("Added to hud.css and previewed live. Common selectors: #HealthBarContent, .currentHealthLabel, #minimap_persp, #TopBar, #Chat.", dim=True))
        self.ed = QPlainTextEdit(css)
        self.ed.setFont(QFont("Consolas", 10))
        self.ed.setPlaceholderText("/* Example:\n.currentHealthLabel {\n    color: #00ffcc;\n}\n*/")
        lay.addWidget(self.ed, 1)
        btns = [button("Apply", self.accept, primary=True), button("Cancel", self.reject), button("Clear", self.ed.clear)]
        if on_import:
            def _pick() -> None:
                if text := on_import():
                    self.ed.setPlainText(text)
            btns.insert(2, button("Load from .css...", _pick))
        lay.addLayout(row(*btns))

    def css_text(self) -> str:
        return self.ed.toPlainText()


class ColorChoice(QWidget):
    """One colour with its name. `live` while the user looks around, `done` with the final one, or "" for the game's own."""

    live = Signal(str)
    done = Signal(str)

    def __init__(self, text: str, start: str) -> None:
        super().__init__()
        self.text, self.start, self.color = text, start, ""
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.b = button(text, self._pick)
        self.b.setStyleSheet("text-align: left;")
        self.b_back = button("Reset", lambda: self._final(""), "Back to the game's colour")
        lay.addWidget(self.b, 1)
        lay.addWidget(self.b_back)
        self.set("")

    def set(self, color: str) -> None:
        self.color = color
        px = QPixmap(16, 16)
        px.fill(QColor(color or self.start))
        self.b.setIcon(QIcon(px))
        self.b_back.setEnabled(bool(color))

    def _final(self, color: str) -> None:
        self.set(color)
        self.done.emit(color)

    def _pick(self) -> None:
        before = self.color
        d = QColorDialog(QColor(before or self.start), self)
        d.setWindowTitle(self.text)
        d.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog)
        d.currentColorChanged.connect(lambda c: (self.set(c.name()), self.live.emit(c.name())))
        self._final(d.currentColor().name() if d.exec() else before)


class Screen(QWidget):
    """The game's screen as it is in a match, with the changes. Everything is in points of a 1920 x 1080 screen."""

    picked = Signal(str)
    moved = Signal(str, int, int)
    dropped = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumSize(560, 315)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.e: dict[str, Any] = {}
        self.part = "health"
        self.back: QImage | None = None
        self.cross: QImage | None = None
        self.parts: dict[str, tuple[int, int, QImage]] = {}
        self.shown: str | None = None
        self._fitted: dict[str, tuple[Any, QImage]] = {}
        self._drag: tuple[QPointF, int, int] | None = None


    def _view(self) -> tuple[float, float, float]:
        k = min(self.width() / W, self.height() / H)
        return k, (self.width() - W * k) / 2, (self.height() - H * k) / 2

    def how(self, key: str) -> dict[str, Any]:
        return {**hud.FULL, **((self.e.get("screen") or {}).get(key) or {})}

    def box(self, key: str) -> QRectF:
        (x, y, w, h), (ax, ay), s = hud.PARTS[key].box, hud.PARTS[key].fixed, self.how(key)
        k = s["size"]
        return QRectF(ax + (x - ax) * k + s["x"], ay + (y - ay) * k + s["y"], w * k, h * k)

    def at(self, pos: QPointF) -> str:
        k, dx, dy = self._view()
        p = QPointF((pos.x() - dx) / k, (pos.y() - dy) / k)
        found = [n for n in hud.PARTS if self.box(n).contains(p)]
        return self.part if self.part in found else min(found, key=lambda n: self.box(n).width() * self.box(n).height(), default="")


    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and (k := self.at(event.position())):
            if k != self.part:
                self.part = k
                self.picked.emit(k)
            s = self.how(k)
            self._drag = (event.position(), int(s["x"]), int(s["y"]))
            self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not self._drag:
            self.setCursor(Qt.CursorShape.SizeAllCursor if self.at(event.position()) else Qt.CursorShape.ArrowCursor)
            return
        start, x, y = self._drag
        d = (event.position() - start) / self._view()[0]
        if self._drag and (abs(d.x()) + abs(d.y()) > 4 or (self.how(self.part)["x"], self.how(self.part)["y"]) != (x, y)):
            self.move_to(round((x + d.x()) / 5) * 5, round((y + d.y()) / 5) * 5)

    def mouseReleaseEvent(self, _event) -> None:  # noqa: N802
        if self._drag:
            self._drag = None
            self.dropped.emit()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        d = {Qt.Key.Key_Left: (-5, 0), Qt.Key.Key_Right: (5, 0), Qt.Key.Key_Up: (0, -5), Qt.Key.Key_Down: (0, 5)}.get(event.key())
        if not d:
            super().keyPressEvent(event)
            return
        s = self.how(self.part)
        self.move_to(int(s["x"]) + d[0], int(s["y"]) + d[1])
        self.dropped.emit()

    def move_to(self, x: int, y: int) -> None:
        """No further than to the edges of the screen."""
        s, b = self.how(self.part), self.box(self.part)
        left, top = b.x() - s["x"], b.y() - s["y"]
        clamp = lambda v, lo, hi: int(min(max(v, min(lo, 0)), max(hi, 0)))  # noqa: E731
        self.moved.emit(self.part, clamp(x, -left, W - b.width() - left), clamp(y, -top, H - b.height() - top))


    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform | QPainter.RenderHint.TextAntialiasing)
        p.fillRect(self.rect(), QColor(C["list"]))
        k, dx, dy = self._view()
        p.translate(dx, dy)
        p.scale(k, k)
        p.setClipRect(QRectF(0, 0, W, H))
        if self.back:
            s = max(W / self.back.width(), H / self.back.height())
            p.drawImage(QRectF((W - self.back.width() * s) / 2, (H - self.back.height() * s) / 2, self.back.width() * s, self.back.height() * s), self.back)
            p.fillRect(QRectF(0, 0, W, H), QColor(0, 0, 0, 90))
        self._part(p, "", hud.FULL, (0, 0))
        self._crosshair(p)
        for key, part in hud.PARTS.items():
            s = self.how(key)
            p.save()
            p.setOpacity(0.12 if s["hide"] else s["clear"])
            self._part(p, key, s, part.fixed)
            p.restore()
            if key == self.part:
                p.setPen(QPen(QColor(C["accent"]), 2 / k, Qt.PenStyle.DashLine))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(self.box(key).adjusted(-6, -6, 6, 6))
        p.end()

    def _part(self, p: QPainter, part: str, s: dict[str, Any], fixed: tuple[int, int]) -> None:
        if part not in self.parts:
            return
        x, y, im = self.parts[part]
        t = hud_files.K * s["size"]
        r = QRectF(fixed[0] + (x * hud_files.K - fixed[0]) * s["size"] + s["x"], fixed[1] + (y * hud_files.K - fixed[1]) * s["size"] + s["y"], im.width() * t, im.height() * t)
        k = self._view()[0] * self.devicePixelRatioF()
        size = QSize(max(1, round(r.width() * k)), max(1, round(r.height() * k)))
        if self._fitted.get(part, (None,))[0] != (im.cacheKey(), size):
            self._fitted[part] = ((im.cacheKey(), size), im.scaled(size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation))
        p.drawImage(r, self._fitted[part][1])

    def _crosshair(self, p: QPainter) -> None:
        c, m = self.e.get("cross") or {}, QPointF(W / 2, H / 2)
        self._part(p, "cross", hud.FULL, (0, 0))
        if self.cross and self.e.get("file"):
            s = float(c.get("size", 48))
            p.drawImage(QRectF(m.x() - s / 2, m.y() - s / 2, s, s), self.cross)

        for x, y in ((-1, -1), (-1, 1), (1, -1), (1, 1)):
            if color := c.get("hit" if x < 0 else "crit"):
                p.save()
                p.translate(m + QPointF(x, y) * 40)
                p.rotate(45 * x * y)
                p.fillRect(QRectF(-10, -1, 20, 2), QColor(color))
                p.restore()


class HudWindow(QDialog):
    def __init__(self, win: Any) -> None:
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Menus and HUD")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.setMinimumSize(1000, 520)
        open_size(self, 1280, 780)
        self.game: Any = None
        self.files: hud_files.Hud | None = None
        self._loading = False
        self._font_keys: tuple[str, ...] | None = None
        self._cross_shown: str | None = None
        self.e: dict[str, Any] = {}
        root = QHBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(12)
        left = QVBoxLayout()
        self.screen_ = Screen()
        self.screen_.picked.connect(self._part)
        self.screen_.moved.connect(self._moved)
        self.screen_.dropped.connect(self._keep)
        left.addWidget(self.screen_, 1)
        left.addWidget(label("Drag a part to another place, or use the arrow keys. This is the HUD of your own Deadlock, drawn from its files.", dim=True))
        root.addLayout(left, 1)

        side = QWidget()
        col = QVBoxLayout(side)
        col.setContentsMargins(0, 0, 8, 0)
        col.setSpacing(5)
        col.addWidget(head("Part of the screen"))
        self.cmb = full_text.FitCombo()
        for k, part in hud.PARTS.items():
            self.cmb.addItem(part.name, k)
        self.cmb.activated.connect(lambda _i: self._part(self.cmb.currentData()))
        col.addWidget(self.cmb)
        self.s = {}
        for k, text in (("size", "Size"), ("clear", "Visible")):
            lo, hi = hud.LIMITS[k]
            s = self.s[k] = Percent(text, lo, hi, 1)
            s.value_changed.connect(lambda v, k=k: self._screen(k, round(v, 2)))
            s.edit_finished.connect(self._keep)
            col.addWidget(s)
        self.chk_hide = QCheckBox("Hide it")
        self.chk_hide.toggled.connect(lambda on: self._screen("hide", on, True))
        self.b_back = button("Put it back", self._put_back, "Place, size and visibility as in the game")
        col.addLayout(row(self.chk_hide, self.b_back, stretch=0))

        col.addWidget(head("Health bar"))
        self.health = {}
        for k, text, std in (("fill", "Health", FILL), ("low", "When it is low", LOW), ("frame", "Frame", FRAME), ("number", "Number", NUMBER)):
            self.health[k] = self._choice(col, "health", k, text, std)
        self.chk_low = QCheckBox("Show low health")
        self.chk_low.setToolTip("Preview how the health bar looks when health is low. This does not change your mod.")
        self.chk_low.toggled.connect(lambda _on: self._draw())
        col.addWidget(self.chk_low)
        self.b_bar_pic = button("Bar picture...", self._pick_bar_picture, "Replace the health bar fill texture with your own picture")
        self.b_bar_reset = button("Reset", lambda: self._reset_hud_picture(hud.GAME_FILL), "Back to the game's health bar picture")
        col.addLayout(row(self.b_bar_pic, self.b_bar_reset, stretch=0))
        self.b_frame_pic = button("Frame picture...", self._pick_frame_picture, "Replace the health bar frame with your own SVG or picture")
        self.b_frame_reset = button("Reset", self._reset_frame_picture, "Back to the game's health bar frame")
        col.addLayout(row(self.b_frame_pic, self.b_frame_reset, stretch=0))

        col.addWidget(head("Crosshair"))
        col.addWidget(label("Colour, gap and thickness of the game's crosshair are in Deadlock's own settings. Here you can use a picture instead.", dim=True))
        self.b_cross = button("Use my own picture", self._pick_cross, "Best is a square PNG with a see-through background", primary=True)
        self.b_no_cross = button("Remove", lambda: self._cross_file(""), "Back to the game's crosshair")
        col.addLayout(row(self.b_cross, self.b_no_cross))
        self.s_cross = Percent("Size", 8, 256, 48, " points", 0)
        self.s_cross.value_changed.connect(lambda v: self._set("cross", "size", round(v)))
        self.s_cross.edit_finished.connect(self._keep)
        col.addWidget(self.s_cross)
        self.chk_only = QCheckBox("Without the game's crosshair")
        self.chk_only.toggled.connect(lambda on: self._set("cross", "only", on, True))
        col.addWidget(self.chk_only)
        self.cross = {k: self._choice(col, "cross", k, text, std) for k, text, std in (("hit", "Mark for a hit", "#ffffff"), ("crit", "Mark for a headshot", "#ffff00"))}

        col.addWidget(head("Colours everywhere"))
        col.addWidget(label("For the whole interface, with the darker and lighter shades that belong to them.", dim=True))
        self.colors = {k: self._choice(col, "colors", k, name, "#ffffff") for k, (name, _d) in hud.COLORS.items()}

        col.addWidget(head("Fonts"))
        self.fonts = {}
        for k, (name, _d) in hud.FONTS.items():
            c = self.fonts[k] = full_text.FitCombo()
            c.activated.connect(lambda _i, k=k, c=c: self._set("fonts", k, c.currentData() or "", True))
            col.addLayout(row(label(f"{name}:", wrap=False), c, stretch=1))
        self.b_font_file = button("Import font...", self._pick_font, "Import a .ttf or .otf font file")
        self.b_font_win = button("From Windows...", self._pick_windows_font, "Pick an installed Windows font and bundle it into your mod")
        col.addLayout(row(self.b_font_file, self.b_font_win))
        self.imported_fonts_box = QWidget()
        self.imported_fonts_lay = QVBoxLayout(self.imported_fonts_box)
        self.imported_fonts_lay.setContentsMargins(0, 0, 0, 0)
        self.imported_fonts_lay.setSpacing(4)
        self.imported_fonts_box.hide()
        col.addWidget(self.imported_fonts_box)
        col.addWidget(label("Import any .ttf/.otf font file or pick one from Windows. Installed automatically on this PC, and bundled with install steps when you share.", dim=True))

        col.addWidget(head("Custom CSS"))
        self.lbl_css = label("No custom CSS added.", dim=True)
        col.addWidget(self.lbl_css)
        self.b_css_file = button("Import .css...", self._pick_css, "Import a Panorama .css stylesheet for the HUD")
        self.b_css_edit = button("Edit CSS...", self._edit_css, "Write or paste custom Panorama CSS rules")
        self.b_css_clear = button("Clear", self._clear_css, "Remove custom CSS")
        col.addLayout(row(self.b_css_file, self.b_css_edit, self.b_css_clear))

        col.addWidget(head("Icons and other pictures"))
        self.b_minimap_pic = button("Minimap picture...", self._pick_minimap_picture, "Replace the minimap background image with your own picture")
        self.b_minimap_reset = button("Reset", lambda: self._reset_hud_picture(hud.GAME_MINIMAP), "Back to the game's minimap picture")
        col.addLayout(row(self.b_minimap_pic, self.b_minimap_reset, stretch=0))
        col.addLayout(row(button("Change icons", lambda: self._pictures("Icons on the screen"), "Opens them on the Icons and portraits page")))
        self.b_all = button("Everything as in the game", self._reset)
        col.addLayout(row(self.b_all))
        col.addStretch(1)
        area = scroll(side)
        area.setFixedWidth(400)
        root.addWidget(area)
        same_keys(self, win)
        win.studio.changed.connect(self._changed)
        self._load()

    def _choice(self, col: QVBoxLayout, group: str, key: str, text: str, std: str) -> ColorChoice:
        c = ColorChoice(text, std)
        c.live.connect(lambda v: self._set(group, key, v))
        c.done.connect(lambda v: self._set(group, key, v, True))
        col.addWidget(c)
        return c


    def _load(self) -> None:
        game = self.win.game

        def work() -> dict[str, Any]:
            out: dict[str, Any] = {"colors": {k: hud.color_now(game, k) for k in hud.COLORS}}
            out["back"] = core.to_qimage(np.asarray(modkit.open_picture(STREET).filter(ImageFilter.GaussianBlur(1.5))))
            return out

        def ok(got: dict[str, Any]) -> None:
            self.game = game
            self.files = hud_files.Hud(game)
            self._font_keys = None
            self._fill_font_combos()
            self.screen_.back = got.get("back")
            for k, c in self.colors.items():
                c.start = got["colors"][k]
            self.refresh()

        self.win.jobs.run("hud look", work, ok, busy="Reading the game's screen")
        self.refresh()


    def _fill_font_combos(self) -> None:
        keys = tuple(sorted((self.e.get("font_files") or {}).keys(), key=str.lower))
        if keys == self._font_keys:
            return
        self._font_keys = keys
        for k, c in self.fonts.items():
            cur = (self.e.get("fonts") or {}).get(k, "")
            c.blockSignals(True)
            c.clear()
            c.addItem("As in the game", "")
            for n in hud.FAMILIES:
                c.addItem({"VALVEOracle": "Deadlock titles", "VALVEPulp": "Deadlock text"}.get(n, n), n)
            for n in keys:
                c.addItem(n, n)
            c.setCurrentIndex(max(0, c.findData(cur)))
            c.blockSignals(False)

    def _refresh_imported_fonts(self) -> None:
        while self.imported_fonts_lay.count():
            it = self.imported_fonts_lay.takeAt(0)
            if w := it.widget():
                w.deleteLater()
            elif lay := it.layout():
                while lay.count():
                    sub = lay.takeAt(0)
                    if sw := sub.widget():
                        sw.deleteLater()
        files = self.e.get("font_files") or {}
        for fam in sorted(files, key=str.lower):
            r = QWidget()
            rl = QHBoxLayout(r)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(6)
            rl.addWidget(label(fam, wrap=False), 1)
            rl.addWidget(button("Remove", lambda _=False, f=fam: self._remove_font(f), "Remove this imported font"))
            self.imported_fonts_lay.addWidget(r)
        self.imported_fonts_box.setVisible(bool(files))

    def _refresh_css_status(self) -> None:
        parts = []
        if f := self.e.get("css_file"):
            parts.append(f"File: {core.own_name(f)}")
        if n := len([ln for ln in str(self.e.get("css") or "").splitlines() if ln.strip()]):
            parts.append(f"{n} inline line{'s' if n != 1 else ''}")
        self.lbl_css.setText(" | ".join(parts) if parts else "No custom CSS added.")
        self.b_css_clear.setEnabled(bool(parts))

    def _frame_path(self) -> str:
        files = getattr(self.win.game, "files", ())
        return hud.GAME_FRAME if hud.GAME_FRAME in files else hud.GAME_FRAME_ALT

    def _refresh_picture_buttons(self) -> None:
        edits = self.win.studio.edits
        has_pic = lambda p: any(x["type"] == "image" and x.get("path") == p for x in edits)  # noqa: E731
        self.b_bar_reset.setEnabled(has_pic(hud.GAME_FILL))
        self.b_frame_reset.setEnabled(has_pic(self._frame_path()))
        self.b_minimap_reset.setEnabled(has_pic(hud.GAME_MINIMAP))

    def refresh(self) -> None:
        self._loading = True
        self.e = self.win.studio.edit("hud", "hud")
        self._fill_font_combos()
        for group, boxes in (("health", self.health), ("cross", self.cross), ("colors", self.colors)):
            for k, c in boxes.items():
                c.set((self.e.get(group) or {}).get(k, ""))
        for k, c in self.fonts.items():
            c.setCurrentIndex(max(0, c.findData((self.e.get("fonts") or {}).get(k, ""))))
        self._refresh_imported_fonts()
        self._refresh_css_status()
        self._refresh_picture_buttons()
        cross = self.e.get("cross") or {}
        self.s_cross.setValue(cross.get("size", 48))
        self.chk_only.setChecked(cross.get("only", True))
        self._loading = False
        self._show_part()
        if self.e.get("file") != self._cross_shown:
            self._show_cross()
        self._show()

    def _show(self) -> None:
        self.screen_.e = self.e
        for w in (self.s_cross, self.chk_only, self.b_no_cross):
            w.setEnabled(bool(self.e.get("file")))
        self._draw()
        self.b_all.setEnabled(any(self.e.get(k) for k in ("screen", "health", "file", "cross", "colors", "fonts", "font_files", "css", "css_file")))
        self.screen_.update()

    def _draw(self) -> None:
        """Has the parts drawn again when their colours, fonts or pictures changed; until then the last ones stay."""
        e = hud_files.with_pictures(self.e, self.win.studio.edits)
        if self.chk_low.isChecked():
            e = {**e, "_low": True}
        want, files = hud_files.key(e), self.files
        if files is None or want == self.screen_.shown:
            return
        self.screen_.shown, e = want, json.loads(json.dumps(e))

        def ok(got: dict[str, Any]) -> None:
            self.screen_.parts = got
            self.screen_.update()

        self.win.jobs.run_live("hud draw", (lambda: files.parts(e)) if want else files.first, ok, self._not_drawn)

    def _not_drawn(self, exc: BaseException) -> None:
        self.screen_.shown = None
        self.win.jobs.on_error(exc)

    def _show_part(self) -> None:
        self._loading = True
        s = {**hud.FULL, **((self.e.get("screen") or {}).get(self.screen_.part) or {})}
        self.cmb.setCurrentIndex(self.cmb.findData(self.screen_.part))
        for k, w in self.s.items():
            w.setValue(s[k])
            w.setEnabled(not s["hide"])
        self.chk_hide.setChecked(s["hide"])
        self.b_back.setEnabled(s != hud.FULL)
        self._loading = False

    def _changed(self, kind: str, _path: str) -> None:
        if kind in ("", "hud") and not self._loading:
            self.refresh()
        elif kind == "image" and self.isVisible():
            self._refresh_picture_buttons()
            self._draw()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._draw()

    def _keep(self) -> None:
        """Into the project."""
        e = clean(self.e)
        if e != clean(self.win.studio.edit("hud", "hud")):
            self._loading = True
            self.win.studio.put({**e, "label": modkit.EDIT_NAMES["hud"]})
            self._loading = False
        self.refresh()

    def _set(self, group: str, key: str, value: Any, final: bool = False) -> None:
        if self._loading:
            return
        self.e.setdefault(group, {})[key] = value
        self._show()
        if final:
            self._keep()

    def _screen(self, key: str, value: Any, final: bool = False) -> None:
        if self._loading:
            return
        self.e.setdefault("screen", {}).setdefault(self.screen_.part, {})[key] = value
        self._show()
        if final:
            self._keep()

    def _part(self, key: str) -> None:
        self.screen_.part = key
        self._show_part()
        self.screen_.update()

    def _moved(self, key: str, x: int, y: int) -> None:
        self.e.setdefault("screen", {}).setdefault(key, {}).update(x=x, y=y)
        self._show()

    def _put_back(self) -> None:
        (self.e.get("screen") or {}).pop(self.screen_.part, None)
        self._keep()

    def _reset(self) -> None:
        self.e = {"type": "hud", "path": "hud"}
        self._keep()


    def _pick_cross(self) -> None:
        if f := core.pick_file(self, "Your crosshair", core.PICTURES):
            self.use_cross(f)

    def use_cross(self, file: str) -> None:
        def work() -> str:
            modkit.open_picture(file)
            return modkit.keep_import(file)

        self.win.jobs.run(("import", "crosshair"), work, self._cross_file, busy="Reading the picture")

    def _cross_file(self, kept: str) -> None:
        self.e["file"] = kept
        self._keep()

    def _show_cross(self) -> None:
        file = self._cross_shown = self.e.get("file")
        self.screen_.cross = None
        if file:
            def ok(im: QImage) -> None:
                if self.e.get("file") == file:
                    self.screen_.cross = im
                    self.screen_.update()

            self.win.jobs.run("crosshair look", lambda: core.to_qimage(np.asarray(hud.crosshair(modkit.open_picture(modkit.source_path(file))))), ok)


    def _pick_font(self) -> None:
        if f := core.pick_file(self, "Import font", core.FONTS):
            self.use_font(f)

    def _pick_windows_font(self) -> None:
        d = WindowsFontDialog(self)
        if d.exec() and (f := d.selected_path()):
            self.use_font(f)

    def use_font(self, file: str) -> None:
        def work() -> tuple[str, str]:
            p = Path(file)
            fam = hud.font_family(p)
            kept = modkit.keep_import(p)
            hud_files.register_font(modkit.source_path(kept), alias=fam)
            return fam, kept

        def ok(got: tuple[str, str]) -> None:
            fam, kept = got
            self.e.setdefault("font_files", {})[fam] = kept
            fonts = self.e.setdefault("fonts", {})
            if not any(fonts.values()):
                for role in hud.FONTS:
                    fonts[role] = fam
            self._keep()
            self.win.say(f"Imported font {fam}.")

        self.win.jobs.run(("import", "font"), work, ok, busy="Reading the font")

    def _remove_font(self, family: str) -> None:
        (self.e.get("font_files") or {}).pop(family, None)
        fonts = self.e.get("fonts") or {}
        for role, val in list(fonts.items()):
            if val == family:
                fonts[role] = ""
        self._keep()

    def _pick_css(self) -> None:
        if f := core.pick_file(self, "Import Panorama CSS", core.CSS_FILES):
            self.use_css(f)

    def use_css(self, file: str) -> None:
        def work() -> str:
            p = Path(file)
            try:
                p.read_text(encoding="utf-8-sig")
            except (OSError, UnicodeDecodeError):
                raise ModError(f"{p.name} could not be read as a text .css file.") from None
            return modkit.keep_import(p)

        def ok(kept: str) -> None:
            self.e["css_file"] = kept
            self._keep()
            self.win.say(f"Imported stylesheet {Path(file).name}.")

        self.win.jobs.run(("import", "css"), work, ok, busy="Reading the stylesheet")

    def _edit_css(self) -> None:
        def load_text() -> str:
            if f := core.pick_file(self, "Load CSS into editor", core.CSS_FILES):
                return Path(f).read_text(encoding="utf-8-sig", errors="replace")
            return ""

        d = CssEditorDialog(str(self.e.get("css") or ""), self, on_import=load_text)
        if d.exec():
            self.e["css"] = d.css_text()
            self._keep()

    def _clear_css(self) -> None:
        self.e.pop("css", None)
        self.e.pop("css_file", None)
        self._keep()

    def _pick_bar_picture(self) -> None:
        if f := core.pick_file(self, "Health bar picture", core.PICTURES):
            self._use_hud_picture(hud.GAME_FILL, f, "Health bar picture")

    def _pick_frame_picture(self) -> None:
        if f := core.pick_file(self, "Health bar frame", core.PICTURES):
            self._use_hud_picture(self._frame_path(), f, "Health bar frame")

    def _reset_frame_picture(self) -> None:
        self._reset_hud_picture(self._frame_path())

    def _pick_minimap_picture(self) -> None:
        if f := core.pick_file(self, "Minimap picture", core.PICTURES):
            self._use_hud_picture(hud.GAME_MINIMAP, f, "Minimap picture")

    def _use_hud_picture(self, path: str, file: str, label_text: str) -> None:
        def work() -> str:
            modkit.open_picture(file)
            return modkit.keep_import(file)

        def ok(kept: str) -> None:
            e = self.win.studio.edit("image", path)
            e["file"] = kept
            e["label"] = label_text
            self.win.studio.put(e)
            self._refresh_picture_buttons()
            self._draw()

        self.win.jobs.run(("import", path), work, ok, busy="Reading the picture")

    def _reset_hud_picture(self, path: str) -> None:
        if e := modkit.find_edit(self.win.studio.project, "image", path):
            self.win.studio.remove(e)
        self._refresh_picture_buttons()
        self._draw()

    def _pictures(self, group: str) -> None:
        self.win.show_page("pictures")
        self.win.pages["pictures"].show_group(group)
        self.win.raise_()
        self.win.activateWindow()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(1280, 780)
