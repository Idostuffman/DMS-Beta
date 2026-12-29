"""Simple or Advanced: how much the windows show. Simple is the default. It only hides controls; nothing that was made with them changes."""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import QObject, Signal

from tools import places

_FILE = places.STATE / "mode.txt"


class _Mode(QObject):
    changed = Signal()


_told = _Mode()
changed = _told.changed
_simple: bool | None = None


def simple() -> bool:
    global _simple
    if _simple is None:
        try:
            _simple = _FILE.read_text(encoding="utf-8").strip() != "advanced"
        except OSError:
            _simple = True
    return _simple


def choose(on: bool, keep: bool = True) -> None:
    """`on`: Simple. `keep=False` leaves the user's own choice on the disk alone."""
    global _simple
    if keep:
        try:
            _FILE.parent.mkdir(parents=True, exist_ok=True)
            _FILE.write_text("simple" if on else "advanced", encoding="utf-8")
        except OSError:
            pass
    if on != simple():
        _simple = on
        changed.emit()


def advanced(widget: Any, used: Callable[[], bool] = lambda: False) -> Any:
    """Shown only in Advanced, or while it is in use: what somebody made must stay within reach."""
    def show() -> None:
        try:
            on = not simple() or used()
            if not (on and widget.parentWidget() is None):
                widget.setVisible(on)
        except RuntimeError:
            pass
    changed.connect(show)
    widget.mode_again = show
    show()
    return widget
