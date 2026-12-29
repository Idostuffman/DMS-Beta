"""The start page: what do you want to make? It leads to the right page and shows the steps there."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import QCheckBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QStackedWidget, QVBoxLayout, QWidget

import dmm
import modkit
from app import full_text
from app import mod_core as core
from app.icons import app_icon, get_icon
from app.mod_widgets import PATH, button, label, open_size, row, scroll
from app.theme import C
from modkit import ModError


@dataclass
class Goal:
    key: str
    icon: str
    title: str
    text: str
    page: str
    kinds: tuple[str, ...]
    steps: tuple[str, str]
    hero: bool = True
    then: Callable[[Any], None] | None = None
    ends: str = "test"
    level: str = "Easy"


GOALS = [
    Goal("skin", "palette", "A new skin", "Other colours, or your own pictures on the clothes", "skins", ("material",),
         ("Click the part you want to change, right on the hero", "Move the colour sliders, or press \"Use my own picture\"")),
    Goal("sound", "speaker", "A new sound", "Voice lines, guns, abilities, music and more", "sounds", ("sound", "soundevent"),
         ("Find the sound in the list and press play to hear it", "Drop your own MP3, WAV or OGG file onto it")),
    Goal("picture", "picture", "A new hero card", "The hero's pictures in the menus", "pictures", ("image",),
         ("Pick the picture you want to change", "Press \"Get a template\", paint your own, and load it with Replace")),
    Goal("hat", "hat", "A hat or other accessory", "Hats, glasses, wings and backpacks that move along", "models", ("model",),
         ("Drag something from the Accessories window onto the hero", "If it needs it, press Move, Turn or Size and drag it until it sits right"), then=lambda w: w.open_accessories(), level="Medium"),
    Goal("part", "cube", "Change a piece of clothing", "Hide, move or recolour one part, or put a logo on it", "models", ("model",),
         ("Click the shirt, the belt or any other part of the hero", "Hide it, colour it, or press \"Put a picture on it\""), level="Medium"),
    Goal("effect", "sparkle", "Change an ability's look", "Other colours, sizes and speeds for the effects", "effects", ("effect",),
         ("Pick the ability in the list", "Change its colour, size, speed or amount"), level="Medium"),
    Goal("hud", "sliders", "The game's screen", "Health bar, crosshair, minimap, icons, colours and fonts", "pictures", ("hud",),
         ("Drag the parts of the screen in the HUD window to where you want them", "Change their size and colours, or use your own crosshair"), hero=False, then=lambda w: w.open_hud(), level="Medium"),
    Goal("map", "light", "Map and Hideout", "Another light and sky, your own posters and signs", "pictures", ("world",),
         ("Move the light sliders in the Map window", "Choose another sky, or press \"Posters and signs\""), hero=False, then=lambda w: w.open_world(), level="Medium"),
    Goal("mod", "folder", "Change a mod I have", "Open a finished mod file and add to it", "files", ("vpk", "file"),
         ("Drop the mod file (.vpk) onto the window", "It is part of your mod now. Change what you like on the other pages"), hero=False, ends="install", level="Medium"),
    Goal("model", "hero", "A whole new body", "Your own 3D model in place of the hero", "models", ("model",),
         ("Drop your 3D model onto the window (GLB, FBX, OBJ or BLEND)", "Check the size, then press Play to see it move"), then=lambda w: w.pages["models"].whole.setExpanded(True), level="Hard"),
    Goal("animation", "run", "Another animation", "New moves for running, shooting or an ability", "animations", ("animation",),
         ("Pick the animation in the list to see it on the hero", "Choose another one in its place, import a file, or pose it yourself"), level="Hard"),
    Goal("taunt", "smile", "A taunt", "Your own moves with sound for a key", "taunts", (),
         ("Press \"Open the Animation Editor\" to make or change one", "Tick \"Include my taunts in this mod\""), hero=False, ends="install", level="Hard"),
]


class Card(QFrame):
    clicked = Signal()

    def __init__(self, icon: QIcon, title: str, text: str, level: str) -> None:
        super().__init__(objectName="GoalCard")
        self.setStyleSheet(f"QFrame#GoalCard {{ background: {C['panel2']}; border: 1px solid {C['edge']}; border-radius: 5px; }}"
                           f"QFrame#GoalCard:hover, QFrame#GoalCard:focus {{ border: 1px solid {C['accent']}; }}")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(f"{title}. {level}. {text}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(12)
        pic = QLabel()
        pic.setPixmap(icon.pixmap(30, 30))
        lay.addWidget(pic)
        col = QVBoxLayout()
        col.setSpacing(2)
        head = label(title)
        head.setStyleSheet("font-weight: 600; font-size: 11pt;")
        how = label(level, wrap=False)
        how.setStyleSheet(f"color: {C['accent'] if level == 'Easy' else C['dim']};")
        col.addLayout(row(head, how, stretch=0))
        col.addWidget(label(text, dim=True))
        lay.addLayout(col, 1)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(event)


def _flag() -> Path:
    return core.LAST_PROJECT.with_name("no_start_page.txt")


def wanted() -> bool:
    return not _flag().exists()


class StartWindow(QDialog):
    def __init__(self, win: Any) -> None:
        super().__init__(win)
        self.win = win
        self.goal: Goal | None = None
        self.setWindowTitle("Start")
        self.setMinimumSize(760, 520)
        open_size(self, 940, 640)
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)
        self.lbl = label("")
        self.lbl.setStyleSheet("font-size: 16pt; font-weight: 600;")
        logo = label()
        logo.setPixmap(app_icon().pixmap(QSize(44, 44), self.devicePixelRatioF()))
        root.addLayout(row(logo, self.lbl, stretch=1))
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        first = QWidget()
        lay = QHBoxLayout(first)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)
        cards = QWidget()
        grid = QGridLayout(cards)
        grid.setContentsMargins(0, 0, 6, 0)
        grid.setSpacing(8)
        self.cards = {}
        for i, g in enumerate(GOALS):
            c = self.cards[g.key] = Card(get_icon(g.icon, C["accent"]), g.title, g.text, g.level)
            c.clicked.connect(lambda g=g: self.choose(g))
            grid.addWidget(c, i // 2, i % 2)
        grid.setRowStretch(len(GOALS) // 2 + 1, 1)
        lay.addWidget(scroll(cards), 3)
        side = QVBoxLayout()
        side.setSpacing(6)
        head = label("Your mods")
        head.setStyleSheet("font-weight: 600;")
        side.addWidget(head)
        self.recent = QListWidget()
        full_text.wrap(self.recent)
        self.recent.setIconSize(QSize(30, 36))
        self.recent.itemClicked.connect(lambda it: self._open(it.data(PATH)))
        side.addWidget(self.recent, 1)
        side.addWidget(label("Click one to open it. Right-click it to move it to the recycle bin.", dim=True))
        QShortcut(QKeySequence("Delete"), self.recent, context=Qt.ShortcutContext.WidgetShortcut).activated.connect(self._bin)
        self.recent.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.recent.customContextMenuRequested.connect(self._menu)
        lay.addLayout(side, 1)
        self.stack.addWidget(first)

        second = QWidget()
        lay2 = QVBoxLayout(second)
        lay2.setContentsMargins(0, 0, 0, 0)
        lay2.setSpacing(8)
        self.ed = QLineEdit(placeholderText="Search", clearButtonEnabled=True)
        self.ed.textChanged.connect(lambda t: [self.heroes.item(i).setHidden(t.lower().strip() not in self.heroes.item(i).text().lower()) for i in range(self.heroes.count())])
        lay2.addWidget(self.ed)
        self.heroes = QListWidget()
        self.heroes.setViewMode(QListWidget.ViewMode.IconMode)
        self.heroes.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.heroes.setMovement(QListWidget.Movement.Static)
        self.heroes.setIconSize(QSize(64, 78))
        self.heroes.setGridSize(QSize(104, 128))
        self.heroes.setWordWrap(True)
        self.heroes.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.heroes.itemClicked.connect(lambda it: self.go(it.data(PATH)))
        lay2.addWidget(self.heroes, 1)
        self.stack.addWidget(second)

        self.b_back = button("Back", self.first, "What do you want to make?")
        self.chk = QCheckBox("Show this when the studio starts")
        self.chk.setChecked(wanted())
        self.chk.toggled.connect(self._remember)
        root.addLayout(row(self.b_back, self.chk, button("Close", self.reject)))
        self.first()

    def first(self) -> None:
        self.goal = None
        self.lbl.setText("What do you want to make?")
        self.stack.setCurrentIndex(0)
        self.b_back.hide()
        self.recent.clear()
        files = sorted(modkit.PROJECTS.glob("*.json"), key=lambda f: -f.stat().st_mtime)
        for f in files:
            it = QListWidgetItem(f.stem, self.recent)
            it.setData(PATH, str(f))
        if not files:
            it = QListWidgetItem("Your mods will be here.", self.recent)
            it.setFlags(Qt.ItemFlag.NoItemFlags)

    def _menu(self, at: Any) -> None:
        if (it := self.recent.itemAt(at)) and it.data(PATH):
            self.recent.setCurrentItem(it)
            m = QMenu(self)
            m.addAction("Open", lambda: self._open(it.data(PATH)))
            m.addAction("Move to the recycle bin", self._bin)
            m.exec(self.recent.viewport().mapToGlobal(at))

    def _bin(self) -> None:
        it = self.recent.currentItem()
        path = Path(it.data(PATH)) if it and it.data(PATH) else None
        if path is None:
            return
        if self.win.studio.path and path.exists() and self.win.studio.path.exists() and path.samefile(self.win.studio.path):
            raise ModError(f"\"{path.stem}\" is open right now. Open or start another mod first.")
        if core.ask(self, "Move to the recycle bin", f"\"{path.stem}\" goes to the recycle bin, and you can bring it back from there. If it is in Deadlock, it stays there. The pictures and models it uses are kept too: in Settings you can clear files that no project uses.",
                    [("go", "Move it to the recycle bin")]) != "go":
            return
        modkit.to_bin([path])
        self.first()

    def choose(self, g: Goal) -> None:
        self.win.need_game()
        self.goal = g
        if not g.hero:
            self.go("")
            return
        self.lbl.setText(f"{g.title}: for whom?")
        self.stack.setCurrentIndex(1)
        self.b_back.show()
        self.ed.clear()
        self.heroes.clear()
        for h in self.win.game.playable():
            it = QListWidgetItem(self.win.pics.get(h["id"]) or get_icon("hero", C["faint"]), h["name"], self.heroes)
            it.setData(PATH, h["id"])
            it.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.ed.setFocus()

    def go(self, hero: str) -> None:
        """Everything for this goal is opened, in the mod on screen or in a new one."""
        g, win = self.goal, self.win
        if win.studio.edits or win.studio.project.get("include_taunts"):
            a = core.ask(self, g.title, f"Should it go into \"{win.studio.project['name']}\", or be a mod of its own?", [("here", f"Into \"{win.studio.project['name']}\""), ("new", "A new mod")])
            if not a:
                return
            if a == "new" and not win.start_new(self._name(g, hero)):
                return
        self.accept()
        if hero:
            win.pick_hero(hero)
        win.show_page(g.page)
        win.guide.begin(g)
        if g.then:
            g.then(win)

    def _name(self, g: Goal, hero: str) -> str:
        return f"{self.win.game.hero(hero)['name']} {g.key}" if hero else {"taunt": "My taunts mod", "hud": "My HUD", "map": "My map mod"}.get(g.key, "My Mod")

    def _open(self, path: str | None) -> None:
        if path:
            self.win.load(Path(path))
            self.accept()

    def _remember(self, on: bool) -> None:
        try:
            _flag().unlink(missing_ok=True) if on else _flag().write_text("The start page is not shown when the studio starts.", encoding="utf-8")
        except OSError:
            pass


class Guide(QWidget):
    """The steps above the page. Each one is ticked by itself."""

    def __init__(self, win: Any) -> None:
        super().__init__()
        self.win, self.goal, self.before = win, None, 0
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 8, 10, 0)
        outer.setSpacing(0)
        card = QFrame(objectName="Guide")
        card.setStyleSheet(f"QFrame#Guide {{ background: {C['panel2']}; border: 1px solid {C['accent']}; border-radius: 5px; }}")
        outer.addWidget(card)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(5)
        self.lbl = label("")
        self.lbl.setStyleSheet("font-weight: 600;")
        lay.addWidget(self.lbl)
        self.steps = [label("") for _ in range(3)]
        for s in self.steps:
            lay.addWidget(s)
        self.b_end = button("Try it in the game", self._end, primary=True)
        lay.addLayout(row(self.b_end, button("Hide these steps", self.close_)))
        self.hide()

    def begin(self, g: Goal) -> None:
        self.goal, self.before = g, self._state()
        self.lbl.setText(g.title)
        self.b_end.setText("Try it in the game" if g.ends == "test" else dmm.button().replace("&", "&&"))
        self.show()
        self.update_()

    def _state(self) -> list[dict[str, Any]]:
        return [modkit.json.loads(modkit.json.dumps(e)) for e in self.win.studio.edits if self.goal is None or e["type"] in self.goal.kinds]

    def update_(self) -> None:
        g = self.goal
        if not g:
            return
        if g.key == "taunt":
            done = bool(self.win.studio.project.get("include_taunts"))
        else:
            now = [e for e in self.win.studio.edits if e["type"] in g.kinds]
            done = now if now != [e for e in self.before if e["type"] in g.kinds] else []
        last = "Try it in the game" if g.ends == "test" else "Make the file for Deadlock Mod Manager" if dmm.installed() else "Put it into Deadlock"
        for i, (s, text) in enumerate(zip(self.steps, (*g.steps, last))):
            first = i == 1 and g.key == "hat" and done and not any(p.get(k) or (p.get("model") or {}).get(k) for e in done for p in e.get("parts") or [] for k in ("move", "turn", "size"))
            here = i == 2 if done else i == 0
            s.setText(f"{'✓' if done and i < 2 and not first else i + 1}   {text}")
            s.setStyleSheet(f"color: {C['text'] if here or not done and i == 1 else C['dim']};" + ("font-weight: 600;" if here else ""))
        self.b_end.setVisible(bool(done))

    def _end(self) -> None:
        self.win.test_in_game() if self.goal.ends == "test" else self.win.build("install")

    def close_(self) -> None:
        self.goal = None
        self.hide()


class Steps(QWidget):
    """The way from a hero to a shared mod, always in sight."""

    def __init__(self, win: Any) -> None:
        super().__init__(objectName="Steps")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.win, self._tried = win, ""
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 4, 10, 4)
        lay.setSpacing(6)
        self.all = [button("", fn, tip) for fn, tip in ((lambda: win.heroes.setFocus(), "The heroes are on the left"), (lambda: win.areas[win.page].setFocus(), "The pages on the right"),
                                                        (lambda: win.test_in_game(), "Starts Deadlock in the Sandbox with your hero"), (win.share, "A zip for a friend, or everything a mod site wants"))]
        for b in self.all:
            b.setFlat(True)
            lay.addWidget(b)
        lay.addStretch(1)

    def tried(self) -> None:
        self._tried = self._now()
        self.update_()

    def _now(self) -> str:
        p = self.win.studio.project
        return modkit.json.dumps([p.get("id"), p.get("include_taunts"), p["edits"]], sort_keys=True, default=str)

    def update_(self) -> None:
        win = self.win
        changed = any(e.get("on", True) for e in win.studio.edits) or bool(win.studio.project.get("include_taunts"))
        done = [bool(win.hero), changed, changed and self._tried == self._now(), False]
        here = done.index(False)
        for i, (b, text) in enumerate(zip(self.all, ("Pick a hero", "Change it", "Try it", "Share it"))):
            b.setText(f"{'✓' if done[i] else i + 1}  {text}")
            b.setEnabled(i < 2 or changed)
            b.setStyleSheet(f"border: none; padding: 2px 8px; color: {C['accent'] if i == here else C['text'] if done[i] else C['dim']};" + ("font-weight: 600;" if i == here else ""))
