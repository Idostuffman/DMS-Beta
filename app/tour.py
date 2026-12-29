"""The first look around: four short notes on the real buttons. It can be skipped, and Settings shows it again. The help shows the three steps of a page the same way."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QFrame, QScrollArea, QVBoxLayout, QWidget

import dmm
from app.mod_widgets import button, label, row
from app.theme import C
from tools import places

_FILE = places.STATE / "tour_seen.txt"


def seen() -> bool:
    return _FILE.exists()


def _remember() -> None:
    try:
        _FILE.parent.mkdir(parents=True, exist_ok=True)
        _FILE.write_text("The first look around was shown.", encoding="utf-8")
    except OSError:
        pass


def stops(win: Any) -> list[tuple[QWidget, str, str]]:
    return [(win.heroes, "Pick a hero", "Click a face here. The hero then stands in the middle, and you can turn it with the mouse."),
            (win.rail, "Choose what to change", "Skins are the easiest start: click a part of the hero and give it another colour."),
            (win.b_test, "Try it", "This starts Deadlock in the Sandbox with your hero, so you see your mod right away. Nobody else is there."),
            (win.b_install, dmm.button(), "When you like it, this makes the finished mod. \"More\" beside it has sharing and taking it out again.")]


def of_page(win: Any, key: str) -> list[tuple[QWidget, str, str]]:
    """The steps of a page, on its own controls."""
    p, hero = win.pages.get(key), win.preview
    three = {"skins": lambda: [(hero, "Click a part", "Such as the coat. Its pictures open on the right."), (p.colors.b_tint, "Pick a colour", "The part gets it at once. The sliders below make it lighter, darker or stronger."),
                               (p.b_main, "Or use a picture", "Your own picture takes the place of the old one. \"Paint on it\" opens the old one in your paint program.")],
             "models": lambda: [(hero, "Click a part", "It lights up under the mouse. Its tools open on the right."), (p.panel, "Change it", "Hide it, move it, or put a picture on it."),
                                (p.whole, "Or bring a whole body", "Open this for a 3D model of your own. You can also drop the file on the window.")],
             "animations": lambda: [(p.list, "Pick an animation", "The hero plays it in the middle."), (p.b_edit, "Pose it yourself", "This opens it in the Animation Editor."), (p.b_replace, "Or take another one", "From another hero, another game, or a file of yours.")],
             "effects": lambda: [(p.tree, "Pick an ability", "Open it to change only one of its effects."), (p.colors, "Give it a colour", "The small fields show old and new."), (win.b_test, "See it in the game", "The effects only play there.")],
             "sounds": lambda: [(p.tree, "Find a sound", "Click a line to hear it."), (p.b_replace, "Put yours in", "Or drop the file on the line. Then cut it and set how loud it is."), (win.b_test, "Hear it in the game", "This starts the Sandbox.")],
             "pictures": lambda: [(p.list, "Pick a picture", "You see it large above the buttons."), (p.b_template, "Get a sheet to paint on", "It has the right size and helping lines."), (p.b_replace, "Put yours in", "Choose the picture you painted, or any other.")],
             "taunts": lambda: [(p.b_editor, "Make a taunt", "The Animation Editor has ready poses and moves to start from."), (p.list, "Your taunts", "Click one to watch it or to choose who has it."), (p.chk, "Put them in the mod", "This has to be ticked. Saving a taunt ticks it for you.")],
             "files": lambda: [(p.b_add, "Add a file", "Choose the .vpk of a finished mod, or drop it on the window."), (p.list, "What is added", "Your own changes always win over these.")]}
    return [s for s in three[key]() if s[0].isVisible()] if p and key in three else []


class Tour(QWidget):
    """Lies over the window; everything but the button it is about is darker."""

    def __init__(self, win: Any, points: list[tuple[QWidget, str, str]] | None = None) -> None:
        super().__init__(win.centralWidget())
        self.win, self.at, self.points = win, 0, points
        self.note = QFrame(self, objectName="TourNote")
        self.note.setStyleSheet(f"QFrame#TourNote {{ background: {C['panel2']}; border: 1px solid {C['accent']}; border-radius: 5px; }}")
        self.note.setFixedWidth(320)
        lay = QVBoxLayout(self.note)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)
        self.head, self.text = label(""), label("")
        self.head.setStyleSheet("font-weight: 600; font-size: 11pt;")
        self.b_next = button("Next", self.next, primary=True)
        lay.addWidget(self.head)
        lay.addWidget(self.text)
        lay.addLayout(row(self.b_next, button("Skip", self.end)))
        win.centralWidget().installEventFilter(self)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.show()
        self.raise_()
        self.setFocus()
        self._place()

    def _stops(self) -> list[tuple[QWidget, str, str]]:
        return self.points or stops(self.win)

    def _into_view(self) -> None:
        w = up = self._stops()[self.at][0]
        while up := up.parentWidget():
            if isinstance(up, QScrollArea):
                up.ensureWidgetVisible(w, 0, 12)

    def _spot(self) -> QRect:
        w = self._stops()[self.at][0]
        return QRect(w.mapTo(self.parentWidget(), QPoint(0, 0)), w.size()).adjusted(-4, -4, 4, 4).intersected(self.rect())

    def _place(self) -> None:
        self.setGeometry(self.parentWidget().rect())
        self._into_view()
        every = self._stops()
        _w, head, text = every[self.at]
        self.head.setText(f"{self.at + 1} of {len(every)}: {head}")
        self.text.setText(text)
        self.b_next.setText("Next" if self.at < len(every) - 1 else "Done" if self.points else "Start")
        self.note.setFixedHeight(self.note.layout().heightForWidth(self.note.width()))
        s, n = self._spot(), self.note.size()
        x = s.left() if s.height() < s.width() * 2 else s.left() - n.width() - 10 if s.left() > n.width() + 10 else s.right() + 10
        y = s.top() if s.height() >= s.width() * 2 else s.bottom() + 10 if s.bottom() + n.height() + 10 < self.height() else s.top() - n.height() - 10
        self.note.move(max(8, min(x, self.width() - n.width() - 8)), max(8, min(y, self.height() - n.height() - 8)))
        self.update()

    def next(self) -> None:
        self.at += 1
        if self.at >= len(self._stops()):
            self.end()
        else:
            self._place()

    def end(self) -> None:
        if not self.points:
            _remember()
        self.parentWidget().removeEventFilter(self)
        self.win.tour = None
        self.hide()
        self.deleteLater()

    def eventFilter(self, _obj: Any, event: Any) -> bool:  # noqa: N802
        if event.type() == event.Type.Resize:
            self._place()
        return False

    def keyPressEvent(self, event: Any) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.end()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.next()

    def mousePressEvent(self, _event: Any) -> None: ...  # noqa: N802

    def paintEvent(self, _event: Any) -> None:  # noqa: N802
        p, s = QPainter(self), self._spot()
        dark = QColor(0, 0, 0, 150)
        for r in (QRect(0, 0, self.width(), s.top()), QRect(0, s.bottom() + 1, self.width(), self.height() - s.bottom()),
                  QRect(0, s.top(), s.left(), s.height()), QRect(s.right() + 1, s.top(), self.width() - s.right(), s.height())):
            p.fillRect(r, dark)
        p.setPen(QPen(QColor(C["accent"]), 2))
        p.drawRect(s)
        p.end()
