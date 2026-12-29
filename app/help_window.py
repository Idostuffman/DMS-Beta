"""The help: the button "I'm stuck" on every window, pages, search, the guided way to a fix, and the report to pass on. Its texts are in help/."""

from __future__ import annotations

import threading
import weakref
from typing import Any, Callable

from PySide6.QtCore import QEvent, QObject, QPoint, QThread, QTimer, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractButton, QApplication, QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QToolTip, QVBoxLayout, QWidget,
)

import compile_words
from app import VERSION, full_text, mode
from app.mod_widgets import PATH, button, label, open_size, row, scroll
from app.theme import C
from modkit import ModError
from tools import doctor, help_book as book, load_line, taunt_studio_pipeline as pipe

STUCK = "I'm stuck"
PAGE_OF = {"StartWindow": "start", "SetupWindow": "setup", "SettingsDialog": "settings", "LibraryWindow": "library", "AccessoryWindow": "accessories", "GamesWindow": "games", "Question": "games",
           "HeroWindow": "blender", "BlenderWindow": "blender", "FormatWindow": "format", "CopyLook": "copy_look", "TakeChanges": "take", "HudWindow": "hud", "WorldWindow": "world", "MapLightWindow": "map_light", "PhotoWindow": "photo",
           "PublishWindow": "publish", "BuildDialog": "build", "LogWindow": "build", "HandOver": "hand", "Several": "hand", "Which": "blender", "MainWindow": "editor", "TauntWheelDialog": "taunts", "TauntHeroesDialog": "taunts",
           "TF2BrowserDialog": "games", "LengthDialog": "editor"}
MARKS = {"good": ("✓", "#4cc27a"), "bad": ("✗", "#e85858"), "note": ("!", C["accent"]), "unknown": ("?", C["dim"]), "skip": ("–", C["dim"])}

_main: Any = None
_help: HelpWindow | None = None


def _studio() -> Any:
    return _main() if _main else None


def about() -> doctor.About:
    w = _studio()
    return doctor.About(w.game if w else None, w.studio.project if w else {}, pipe.load_manifest())


def _load_line(help_: HelpWindow) -> None:
    from app import mod_core as core
    w = _studio()
    if core.ask(help_, "Let Deadlock load mods", "The studio writes the missing lines into Deadlock's file gameinfo.gi. It keeps a copy of the file first, and you can take it back here at any time. Close Deadlock before.\n\n"
                "Valve has published no rules for mods, so using them is at your own risk.", [("go", "Keep a copy and write the lines")]) != "go":
        return
    load_line.turn_on(w.game)
    core.tell(help_, "Done", "Deadlock loads mods again from its next start.")
    help_.again()


def _undo_line(help_: HelpWindow) -> None:
    load_line.undo(_studio().game)
    from app import mod_core as core
    core.tell(help_, "Done", "Deadlock's file is as it was before.")
    help_.again()


def _to_studio(help_: HelpWindow, then: Callable[[Any], Any]) -> None:
    """Goes to the main window for `then`. Windows that lie over it and block it are closed first; a build that runs is never cut off."""
    w, over = _studio(), []
    up = help_.parentWidget()
    while up is not None and up is not w:
        if isinstance(up, QDialog) and up.isModal():
            over.append(up)
        up = up.parentWidget()
    if any(getattr(d, "worker", None) is not None and d.worker.isRunning() for d in over):
        raise ModError("The studio is still making your mod.\nWait until it is done, then try again.")
    help_.close()
    for d in over:
        d.reject()

    def go() -> None:
        w.raise_()
        w.activateWindow()
        then(w)
    QTimer.singleShot(0, w, go)


def _name(w: Any) -> None:
    w.ed_name.setFocus()
    w.ed_name.selectAll()


ACTIONS: dict[str, tuple[str, Callable[[Any], None]]] = {
    "setup": ("Open the setup", lambda h: _to_studio(h, lambda w: w.open_setup())),
    "load_line": ("Let Deadlock load mods", _load_line),
    "undo_line": ("Take the file back", _undo_line),
    "library": ("Open the Mod Library", lambda h: _to_studio(h, lambda w: w.open_library())),
    "build": ("Make the mod now", lambda h: _to_studio(h, lambda w: w.build("install"))),
    "addons": ("Show the folder", lambda _h: QDesktopServices.openUrl(QUrl.fromLocalFile(str(_studio().game.dir / "addons")))),
    "page:models": ("Go to Body and clothes", lambda h: _to_studio(h, lambda w: w.show_page("models"))),
    "name": ("Change the title", lambda h: _to_studio(h, _name)),
}


class HelpWindow(QDialog):
    checked = Signal(int, str, object)

    def __init__(self, parent: QWidget | None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Help")
        self.setModal(False)
        open_size(self, 900, 640)
        root = QHBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(12)
        left = QVBoxLayout()
        left.setSpacing(6)
        self.ed = QLineEdit(placeholderText="What do you see?", clearButtonEnabled=True)
        self.ed.setToolTip("Such as: model is red, skirt doesn't move, mod not showing")
        self.ed.textChanged.connect(lambda _t: self._fill())
        left.addWidget(self.ed)
        self.list = QListWidget()
        full_text.wrap(self.list)
        self.list.setFixedWidth(250)
        self.list.currentItemChanged.connect(lambda it, _old: it and it.data(PATH) and self._open(*it.data(PATH)))
        left.addWidget(self.list, 1)
        root.addLayout(left)
        self.right = QVBoxLayout()
        self.right.setSpacing(8)
        root.addLayout(self.right, 1)
        self.area: QWidget | None = None
        self.right.addLayout(row(button("Copy a help report", self.report, "For somebody who helps you. You see it before it is copied."), button("Close", self.close)))
        self.step, self.look, self.found = "skins", 0, {}
        self.shown: tuple[str, str] = ("", "")
        self.checked.connect(self._result)


    def begin(self, step: str, problem: str = "", topic: str = "") -> None:
        """Opens at the page of a step, or right at a problem or topic."""
        self.step = step
        self.ed.blockSignals(True)
        self.ed.clear()
        self.ed.blockSignals(False)
        self._fill(("topic", topic) if topic else ("problem", problem) if problem else ("page", step))
        self.show()
        self.raise_()
        self.activateWindow()
        self.ed.setFocus()

    def _fill(self, want: tuple[str, str] | None = None) -> None:
        text = self.ed.text().strip()
        self.list.blockSignals(True)
        self.list.clear()

        def head(name: str) -> None:
            it = QListWidgetItem(name, self.list)
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            f = it.font()
            f.setBold(True)
            it.setFont(f)

        def add(kind: str, id_: str) -> None:
            it = QListWidgetItem({"page": lambda: book.pages()[id_]["title"], "problem": lambda: book.problems()[id_]["title"], "topic": lambda: book.topics()[id_]["title"], "word": lambda: f"What is {id_}?"}[kind](), self.list)
            it.setData(PATH, (kind, id_))
        if text:
            got = book.search(text)
            head("This may be it" if got else "Nothing was found. Try other words, or look through all problems:")
            for k in got or [("problem", p) for p in book.problems()]:
                add(*k)
        else:
            head("Where you are")
            add("page", self.step)
            head("What usually goes wrong here")
            here = book.pages()[self.step]["wrong"]
            for p in here:
                add("problem", p)
            if book.topics():
                head("Good to know")
                for k in book.topics():
                    add("topic", k)
            head("Other problems")
            for p in book.problems():
                if p not in here:
                    add("problem", p)
            head("Every screen")
            for k in book.pages():
                if k != self.step:
                    add("page", k)
            head("Words")
            for w in book.words():
                add("word", w["word"])
        self.list.blockSignals(False)
        for i in range(self.list.count()):
            if (d := self.list.item(i).data(PATH)) and (want is None or tuple(d) == want):
                self.list.setCurrentRow(i)
                return


    def _new(self) -> QVBoxLayout:
        inner = QWidget()
        col = QVBoxLayout(inner)
        col.setContentsMargins(0, 0, 8, 0)
        col.setSpacing(8)
        area = scroll(inner)
        if self.area:
            self.right.replaceWidget(self.area, area)
            self.area.hide()
            self.area.deleteLater()
        else:
            self.right.insertWidget(0, area, 1)
        self.area = area
        return col

    @staticmethod
    def _head(col: QVBoxLayout, text: str, big: bool = False) -> None:
        lbl = label(text)
        lbl.setStyleSheet("font-size: 13pt; font-weight: 600;" if big else f"font-weight: 600; color: {C['accent']};")
        col.addWidget(lbl)

    def _open(self, kind: str, id_: str) -> None:
        self.shown = kind, id_
        self.look += 1
        col = self._new()
        if kind == "word":
            w = next(w for w in book.words() if w["word"] == id_)
            self._head(col, f"What is {id_}?", True)
            col.addWidget(label(w["text"]))
        elif kind == "page":
            p = book.pages()[id_]
            self._head(col, p["title"], True)
            if _studio() and id_ in _studio().pages:
                col.addLayout(row(button("Show me", lambda: self._do(lambda _h: self._show_me(id_)), "Points at the real buttons, one after the other", primary=True)))
            for head, text in (("What this does", p["what"]), ("What you need first", p["need"]), ("How to do it", "\n".join(f"{i}.  {s}" for i, s in enumerate(p["how"], 1))), ("How you can tell that it worked", p["works"])):
                self._head(col, head)
                col.addWidget(label(text))
            if p["wrong"]:
                self._head(col, "What usually goes wrong")
                for w in p["wrong"]:
                    b = button(book.problems()[w]["title"], lambda w=w: self._jump("problem", w))
                    b.setStyleSheet("text-align: left; padding: 6px 10px;")
                    col.addWidget(b)
        elif kind == "topic":
            t = book.topics()[id_]
            self._head(col, t["title"], True)
            for sec in t["sections"]:
                self._head(col, sec["head"])
                col.addWidget(label(sec["text"]))
        else:
            self._problem(col, book.problems()[id_])
        col.addStretch(1)

    def _jump(self, kind: str, id_: str) -> None:
        for i in range(self.list.count()):
            if (d := self.list.item(i).data(PATH)) and tuple(d) == (kind, id_):
                self.list.setCurrentRow(i)
                return
        self._open(kind, id_)

    def _show_me(self, page: str) -> None:
        _to_studio(self, lambda w: w.show_steps(page))

    def again(self) -> None:
        self._open(*self.shown)

    def _problem(self, col: QVBoxLayout, p: dict[str, Any]) -> None:
        """First what the studio can look up by itself, then one question at a time."""
        self._head(col, p["title"], True)
        self._head(col, "Why this happens")
        col.addWidget(label("\n".join(f"•  {c}" for c in p["causes"])))
        if p.get("note"):
            col.addWidget(label(p["note"], dim=True))
        self.found, self.waiting, self.at = {}, list(p["checks"]), 0
        self._head(col, "What the studio looked at for you")
        self.results = QVBoxLayout()
        self.results.setSpacing(6)
        col.addLayout(self.results)
        self.lbl_wait = label("Looking.", dim=True)
        col.addWidget(self.lbl_wait)
        self.steps = QVBoxLayout()
        self.steps.setSpacing(8)
        col.addLayout(self.steps)
        if p["links"]:
            self._head(col, "To read more (opens in your browser)")
            for u in p["links"]:
                lbl = label(f"<a style='color: {C['accent']};' href='{u}'>{u.split('//')[1].split('/')[0]}: {u.rstrip('/').rsplit('/', 1)[1].replace('-', ' ')}</a>")
                lbl.setOpenExternalLinks(True)
                lbl.setToolTip(u)
                col.addWidget(lbl)
        look, what = self.look, about()

        def work() -> None:
            for k in p["checks"]:
                if look != self.look:
                    return
                try:
                    r = doctor.run(k, what)
                except Exception as exc:  # noqa: BLE001
                    r = doctor.Result("unknown", f"This could not be checked ({type(exc).__name__}).")
                try:
                    self.checked.emit(look, k, r)
                except RuntimeError:
                    return
        if p["checks"]:
            threading.Thread(target=work, daemon=True).start()
        else:
            self._ask()

    def _result(self, look: int, key: str, r: doctor.Result) -> None:
        if look != self.look:
            return
        self.found[key] = r
        self.waiting.remove(key)
        if r.state != "skip":
            mark, color = MARKS[r.state]
            m = label(mark, wrap=False)
            m.setStyleSheet(f"color: {color}; font-weight: 700;")
            m.setFixedWidth(16)
            m.setAlignment(Qt.AlignmentFlag.AlignTop)
            text = label(r.text + (f"\n{r.fix}" if r.fix and r.state != "good" else ""))
            self.results.addLayout(row(m, text, stretch=1))
            if r.do in ACTIONS and r.state != "good" and _studio():
                name, fn = ACTIONS[r.do]
                self.results.addLayout(row(button(name, lambda: self._do(fn), primary=r.state == "bad")))
            if key == "loads" and _studio() and _studio().game and load_line.can_undo(_studio().game):
                name, fn2 = ACTIONS["undo_line"]
                self.results.addLayout(row(button(name, lambda: self._do(fn2), "Deadlock's file as it was before the studio wrote into it")))
        if not self.waiting:
            self._ask()

    def _do(self, fn: Callable[[Any], None]) -> None:
        try:
            fn(self)
        except (ModError, OSError) as exc:
            from app import mod_core as core
            core.show_error(self, exc)

    def _ask(self) -> None:
        """The next question, or the end of the way."""
        self.lbl_wait.hide()
        if self.found and all(r.state == "skip" for r in self.found.values()):
            self.lbl_wait.setText("There was nothing to look at: this mod has no change of that kind yet.")
            self.lbl_wait.show()
        while self.steps.count():
            it = self.steps.takeAt(0)
            if w := it.widget():
                w.hide()
                w.deleteLater()
        box = QWidget()
        col = QVBoxLayout(box)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(8)
        self.steps.addWidget(box)
        steps = book.problems()[self.shown[1]]["steps"]
        if self.at == 0 and any(r.state == "bad" for r in self.found.values()):
            col.addWidget(label("Start with the red point above. If that was not it, go on here:"))
        if self.at < len(steps):
            s = steps[self.at]
            self._head(col, f"Question {self.at + 1} of {len(steps)}")
            col.addWidget(label(s["ask"]))
            self.b_yes, self.b_no = button("Yes", lambda: self._yes(box, col, s)), button("No", self._next)
            col.addLayout(row(self.b_yes, self.b_no))
        else:
            self._head(col, "Still stuck?")
            col.addWidget(label("That is all the studio knows about this. Copy a help report and ask in a Deadlock modding community. Your name and your folders are taken out of it."))

    def _yes(self, box: QWidget, col: QVBoxLayout, s: dict[str, str]) -> None:
        self.b_yes.setEnabled(False)
        self.b_no.setEnabled(False)
        col.addWidget(label(s["yes"]))
        col.addWidget(label("Did that help?"))
        self.b_helped, self.b_more = button("Yes, it works", self.close), button("No, go on", self._next)
        col.addLayout(row(self.b_helped, self.b_more))

    def _next(self) -> None:
        self.at += 1
        self._ask()


    def report(self) -> None:
        log = compile_words.log_file()
        try:
            text = log.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        found = list(self.found.items()) if self.shown[0] == "problem" else []
        self.rep = Report(book.report(about(), VERSION, text, found), self)
        self.rep.open()


class Report(QDialog):
    """Shows all of it before anything is copied. Nothing is sent."""

    def __init__(self, text: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle("Help report")
        open_size(self, 760, 560)
        root = QVBoxLayout(self)
        root.addWidget(label("This is what gets copied. You can change it here. Your name and folders are taken out; look over it once before you pass it on. The studio sends nothing by itself."))
        self.text = QPlainTextEdit(text)
        root.addWidget(self.text, 1)
        self.b_copy = button("Copy it", self._copy, primary=True)
        root.addLayout(row(self.b_copy, button("Close", self.accept)))

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(self.text.toPlainText())
        self.b_copy.setText("Copied")


def open_help(window: Any, problem: str = "", topic: str = "") -> HelpWindow:
    """The help for the step that `window` is about. One window for all; it belongs to the one that asked, so it stays above it."""
    global _help
    name = type(window).__name__
    step = window.page if name == "ModWindow" else window.step if isinstance(window, HelpWindow) else PAGE_OF.get(name, "start")
    owner = QApplication.activeModalWidget() or window
    while isinstance(owner, (HelpWindow, Report)):
        owner = owner.parentWidget()
    if _help is not None:
        try:
            _help.close()
            _help.deleteLater()
        except RuntimeError:
            pass
    _help = HelpWindow(owner)
    if owner is None or owner.isModal():
        _help.setModal(True)
    _help.begin(step, problem, topic)
    if owner is None and QThread.currentThread().loopLevel() == 0:
        _help.exec()
    return _help


class _Everywhere(QObject):
    """Puts the button on windows when they first open, and explains words under the mouse."""

    def eventFilter(self, o: QObject, event: QEvent) -> bool:  # noqa: N802
        t = event.type()
        if t == QEvent.Type.Show and isinstance(o, QWidget) and o.isWindow():
            name = type(o).__name__
            if (name in PAGE_OF or name == "ModWindow") and not hasattr(o, "b_stuck"):
                _put(o)
        elif t == QEvent.Type.ToolTip and mode.simple() and isinstance(o, (QLabel, QAbstractButton)) and (more := book.explain(o.text())):
            tip = o.toolTip()
            QToolTip.showText(event.globalPos() + QPoint(8, 12), f"{tip}\n\n{more}" if tip else more, o)
            return True
        return False


def _put(w: Any) -> None:
    global _main
    if type(w).__name__ == "ModWindow":
        _main = weakref.ref(w)
    b = w.b_stuck = button(STUCK, lambda: open_help(w), "Help for what you are doing right now (F1)")
    b.setAutoDefault(False)
    QShortcut(QKeySequence("F1"), w).activated.connect(lambda: open_help(w))
    if isinstance(w, QMainWindow):
        b.setStyleSheet("padding: 1px 10px;")
        w.statusBar().addPermanentWidget(b)
        return
    root = w.layout()
    if not root:
        return
    last = root.itemAt(root.count() - 1).layout() if root.count() and isinstance(root, QVBoxLayout) else None
    if isinstance(last, QHBoxLayout):
        tall = max((w_.minimumHeight() for i in range(last.count()) if isinstance(w_ := last.itemAt(i).widget(), QPushButton)), default=0)
        if tall > b.minimumHeight():
            b.setMinimumHeight(tall)
        last.insertWidget(0, b)
    elif isinstance(root, QVBoxLayout):
        root.addLayout(row(b))
    elif isinstance(root, QHBoxLayout) and root.count() and isinstance(col := root.itemAt(0).layout(), QVBoxLayout):
        col.addLayout(row(b))


def start(app: QApplication) -> None:
    app.help_everywhere = _Everywhere(app)
    app.installEventFilter(app.help_everywhere)


def error_box(parent: Any, title: str, exc: BaseException) -> None:
    """An error in plain words: what went wrong, what to do, and the way to the help."""
    import traceback
    book.remember(exc)
    box = QMessageBox(QMessageBox.Icon.Warning, title, "", QMessageBox.StandardButton.Ok, parent)
    if isinstance(exc, RuntimeError) and not type(exc) is RecursionError:
        text, _, more = str(exc).partition("\n")
        box.setText(text)
        box.setInformativeText(more[:900])
        problem = book.problem_of(str(exc))
    else:
        known = book.for_error(exc)
        box.setText(known.what if known else "Something went wrong, and the last step was not finished.")
        box.setInformativeText(known.then if known else "The studio doesn't know this problem. Do it again. If it comes back, press \"Help with this\" and copy a help report for somebody who helps you.")
        box.setDetailedText(book.scrub("".join(traceback.format_exception(exc))))
        problem = known.problem if known else ""
    box.setDefaultButton(QMessageBox.StandardButton.Ok)
    box.setEscapeButton(QMessageBox.StandardButton.Ok)
    more_help = box.addButton("Help with this", QMessageBox.ButtonRole.HelpRole)
    box.exec()
    if box.clickedButton() is more_help:
        open_help(parent.window() if isinstance(parent, QWidget) else _studio(), problem)
