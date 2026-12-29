"""The app's icons: open-source Lucide & Tabler SVG icons on a 24 x 24 grid, drawn sharp at every size and screen scaling."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QIconEngine, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from app.theme import C

ICONS_DIR = Path(__file__).with_name("pictures") / "icons"
SAME = {"prop": "cube", "object": "cube", "tab_transform": "cube", "tab_character": "hero", "tab_weapon": "weapon", "tab_cosmetic": "hat", "tab_camera": "camera", "tab_light": "light",
        "tab_rig": "bone", "tab_anim": "run", "tab_scene": "scene", "overlays": "eye_on", "settings": "gear"}


def _draw(svg: QSvgRenderer, px: int) -> QPixmap:
    pic = QPixmap(px, px)
    pic.fill(Qt.GlobalColor.transparent)
    p = QPainter(pic)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    svg.render(p, QRectF(0, 0, px, px))
    p.end()
    return pic


@lru_cache(None)
def _svg(name: str, color: str) -> QSvgRenderer:
    key = SAME.get(name, name)
    raw = (ICONS_DIR / f"{key}.svg").read_text(encoding="utf-8").replace("currentColor", color)
    return QSvgRenderer(QByteArray(raw.encode("utf-8")))


@lru_cache(None)
def _pixmap(name: str, color: str, px: int) -> QPixmap:
    """Rendered lazily on first use at the requested pixel size."""
    return _draw(_svg(name, color), px)


class _SvgIconEngine(QIconEngine):
    """Renders SVG icons on demand at the exact pixel size and DPI instead of pre-rasterizing 37 sizes up front."""

    def __init__(self, name: str, color: str, on: str) -> None:
        super().__init__()
        self.name, self.color, self.on = name, color, on

    def _color(self, mode: QIcon.Mode, state: QIcon.State) -> str:
        if mode == QIcon.Mode.Disabled:
            return C["faint"]
        c = self.on if state == QIcon.State.On and self.on else self.color
        if mode == QIcon.Mode.Selected and c in (C["dim"], C["faint"]):
            return C["text"]
        return c

    def paint(self, painter: QPainter, rect: QRect, mode: QIcon.Mode, state: QIcon.State) -> None:
        dpr = painter.device().devicePixelRatioF() if painter.device() else 1.0
        side = max(1, min(rect.width(), rect.height()))
        px = max(1, round(side * dpr))
        x = rect.x() + (rect.width() - side) // 2
        y = rect.y() + (rect.height() - side) // 2
        painter.drawPixmap(QRect(x, y, side, side), _pixmap(self.name, self._color(mode, state), px))

    def scaledPixmap(self, size: QSize, mode: QIcon.Mode, state: QIcon.State, scale: float) -> QPixmap:  # noqa: N802
        px = max(1, round(max(1, min(size.width(), size.height())) * max(scale, 1.0)))
        pic = _pixmap(self.name, self._color(mode, state), px)
        if scale != 1.0:
            pic = QPixmap(pic)
            pic.setDevicePixelRatio(scale)
        return pic

    def pixmap(self, size: QSize, mode: QIcon.Mode, state: QIcon.State) -> QPixmap:
        return self.scaledPixmap(size, mode, state, 1.0)

    def clone(self) -> "_SvgIconEngine":
        return _SvgIconEngine(self.name, self.color, self.on)


@lru_cache(None)
def get_icon(name: str, color: str = "#c4cbd6", on: str = "") -> QIcon:
    """`on` is the colour while the button is switched on. The widget's icon size decides how big it is drawn."""
    return QIcon(_SvgIconEngine(name, color, on))


LOGO = Path(__file__).with_name("pictures") / "logo.png"


@lru_cache(maxsize=None)
def app_icon() -> QIcon:
    """The app's logo: for the window, the taskbar and the start page."""
    big, icon = QImage(str(LOGO)), QIcon()
    for px in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        icon.addPixmap(QPixmap.fromImage(big.scaled(px, px, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)))
    return icon
