"""The setup: what the studio found on this PC, what is missing, and how to get it. Shown at the first start, and when something needed is gone."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QObject, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QComboBox, QDialog, QFrame, QHBoxLayout, QVBoxLayout, QWidget

import modkit
from app import mod_core as core
from app.icons import app_icon, get_icon
from app.mod_widgets import button, label, open_size, row, scroll
from app.theme import C
from tools import blender_addon, places, setup_check as check
from tools import taunt_studio_pipeline as pipe

WAIT = 10_000
GOOD, BAD = "#4cc27a", "#e06c6c"


def _flag() -> Path:
    return core.LAST_PROJECT.with_name("setup.json")


def gone() -> list[str]:
    """What is needed and not where it was."""
    paths = pipe.load_manifest().get("paths") or {}
    return [p.key for p in check.PROGRAMS if p.needed and not check.is_it(p, str(paths.get(p.path) or ""))]


def without() -> list[str] | None:
    """What the user goes on without; None: the setup was never finished."""
    try:
        return list(json.loads(_flag().read_text(encoding="utf-8"))["without"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def remember(missing: list[str]) -> None:
    try:
        _flag().parent.mkdir(parents=True, exist_ok=True)
        _flag().write_text(json.dumps({"without": missing}), encoding="utf-8")
    except OSError:
        pass


def store(found: dict[str, str]) -> dict[str, tuple[str, str]]:
    """Keeps the places; {key: (before, now)} for those that changed."""
    m = pipe.load_manifest()
    paths, out = m.setdefault("paths", {}), {}
    for key, path in found.items():
        name = check.BY_KEY[key].path
        if path and str(paths.get(name) or "") != path:
            out[key] = (str(paths.get(name) or ""), path)
            paths[name] = path
    if out:
        pipe.save_manifest(m)
    return out


def shortcut_place() -> Path:
    desk = next((f for f in reversed(check.own_folders()) if f.name.lower() in ("desktop", "schreibtisch") and f.is_dir()), Path.home() / "Desktop")
    return desk / "Deadlock Modding Studio.lnk"


def make_shortcut(at: Path) -> None:
    exe = Path(sys.executable).with_name("pythonw.exe")
    env = {**os.environ, "DMS_AT": str(at), "DMS_EXE": str(exe if exe.exists() else sys.executable), "DMS_ARG": f'"{check.ROOT / "DeadlockTauntStudio.pyw"}"', "DMS_DIR": str(Path.home() if places.INSTALLED else check.ROOT),
           "DMS_ICON": str(Path(__file__).with_name("pictures") / "logo.ico")}
    code = "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:DMS_AT);$s.TargetPath=$env:DMS_EXE;$s.Arguments=$env:DMS_ARG;$s.WorkingDirectory=$env:DMS_DIR;$s.IconLocation=$env:DMS_ICON;$s.Save()"
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", code], env=env, capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        pass
    if not at.exists():
        raise core.ModError("Windows did not let me put the studio on your desktop.\n" + ("You can always start it from the Start menu." if places.INSTALLED else
                            "You can always start it with \"Start Deadlock Modding Studio.bat\" in its folder."))


def panel_notes() -> Path:
    """Which Blender has the Deadlock panel."""
    return core.LAST_PROJECT.with_name("blender_panel.json")


def panel_box() -> Path:
    """Where that panel and the studio leave messages for each other."""
    return modkit.IMPORTS / "blender" / "box"


BY_HAND = "In Blender, open Edit, Preferences, Add-ons, {how}. Pick this file:\n{file}\n\nThen press N in the 3D view and click \"Deadlock\"."


class PanelRow(QWidget):
    """Adds the Deadlock panel to one Blender, brings it up to date, and takes it out. Nothing happens in Blender before a button is pressed and the question is answered."""

    def __init__(self, win: Any, quiet: bool = False) -> None:
        """`quiet`: gone as long as there is nothing to do."""
        super().__init__()
        self.win, self.quiet, self.exe = win, quiet, ""
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.lbl = label("", dim=True)
        lay.addWidget(self.lbl)
        self.b_add = button("Add the Deadlock panel to Blender", self.add, "A tab beside the 3D view of Blender, with buttons to load a hero, look for problems and send your model here")
        self.b_out = button("Take the panel out", self.take_out, "Blender is then as it was before")
        lay.addLayout(row(self.b_add, self.b_out))
        self.hide()

    def show_for(self, exe: str) -> None:
        """Another Blender is chosen."""
        self.exe = exe
        self.hide()
        if exe:
            self._work(lambda: check.blender_version(exe), lambda _v: self._state(), lambda _e: None)

    def _work(self, fn: Callable[[], Any], ok: Callable[[Any], None], fail: Callable[[BaseException], None], busy: str = "") -> None:
        exe = self.exe

        def back(call: Callable[[Any], None]) -> Callable[[Any], None]:
            def go(result: Any) -> None:
                try:
                    if exe == self.exe:
                        call(result)
                except RuntimeError as exc:
                    if isinstance(exc, core.ModError):
                        raise

            return go
        self.win.jobs.run(("blender panel", id(self)), fn, back(ok), back(fail), busy=busy, light=True)

    def _state(self, said: str = "") -> None:
        if check.blender_version(self.exe, ask=False) < check.LINK_FROM:
            self.hide()
            return
        have, new = blender_addon.installed(self.exe, panel_notes()), blender_addon.version()
        self.b_add.setText("Update the Deadlock panel" if have else "Add the Deadlock panel to Blender")
        self.b_add.setVisible(have != new)
        self.b_out.setVisible(bool(have) and not self.quiet)
        for b in (self.b_add, self.b_out):
            b.setEnabled(True)
        self.lbl.setText(said or ("There is a new version of the Deadlock panel for Blender." if have and have != new else
                                  "Blender has the Deadlock panel. Press N in its 3D view and click \"Deadlock\"." if have else
                                  "If you like: a small panel inside Blender that loads heroes, looks for problems and sends your model here."))
        self.setVisible(bool(said) or not self.quiet or have != new)

    def _start(self, text: str) -> None:
        self.lbl.setText(text)
        for b in (self.b_add, self.b_out):
            b.setEnabled(False)

    def _closed(self) -> bool:
        """No Blender is open any more. One that closes later could write its older settings over ours."""
        while blender_addon.is_open():
            if core.ask(self, "Blender is open", "Please save your work and close Blender first. When it closes, it may write its older settings over the new ones.", [("again", "I have closed it")]) != "again":
                return False
        return True

    def add(self) -> None:
        exe, name = self.exe, check.blender_name(self.exe, True)
        have = blender_addon.installed(exe, panel_notes())
        text = (f"This puts the new version of the panel into {name}." if have else
                f"This adds a small panel to {name} and saves it in Blender's settings. You can take it out again at any time: press Settings, then \"Check My Setup\".")
        if core.ask(self, "The Deadlock panel", text, [("yes", "Update the panel" if have else "Add the panel")]) != "yes" or not self._closed():
            return
        self._start(f"Adding the panel to {name}. This takes a few seconds.")

        def fail(exc: BaseException) -> None:
            self._state()
            self._by_hand(exc)
        self._work(lambda: blender_addon.install(exe, panel_box(), panel_notes()), lambda _v: self._state(f"The panel is in {name}. Start Blender, press N in the 3D view and click \"Deadlock\"."), fail,
                   f"Adding the panel to {name}")

    def take_out(self) -> None:
        exe, name = self.exe, check.blender_name(self.exe, True)
        if core.ask(self, "The Deadlock panel", f"This takes the panel out of {name}. Your Blender files stay as they are.", [("yes", "Take it out")]) != "yes" or not self._closed():
            return
        self._start(f"Taking the panel out of {name}.")

        def fail(exc: BaseException) -> None:
            self._state()
            self.win.error(exc)
        self._work(lambda: blender_addon.remove(exe, panel_notes()), lambda _n: self._state(f"The panel is not in {name} any more."), fail, f"Taking the panel out of {name}")

    def _by_hand(self, exc: BaseException) -> None:
        if not isinstance(exc, core.ModError) or not str(exc).startswith(blender_addon.REFUSED):
            self.win.error(exc)
            return
        if core.ask(self, "The Deadlock panel", f"{exc}\n\nYou can also add it yourself: save it as a file here, and pick that file in Blender.", [("save", "Save the panel as a file")]) != "save":
            return
        if not (to := core.save_file(self, "Save the panel", "Deadlock panel for Blender.zip", "Zip file (*.zip)")):
            return
        new = check.blender_version(self.exe, ask=False) >= check.PANEL_FROM
        blender_addon.pack(Path(to), new, panel_box())
        core.tell(self, "The Deadlock panel", BY_HAND.format(how="and choose \"Install from Disk\" in the menu at the top right" if new else "and press \"Install\"", file=to))


class _Later(QObject):
    """Brings what a search found to the window; dropped when the window is gone."""

    found = Signal(str, object)


class Line(QFrame):
    """One program: what it is for, and whether it is here."""

    def __init__(self, prog: check.Program, owner: "SetupWindow") -> None:
        super().__init__(objectName="SetupLine")
        self.prog, self.path, self.bad, self._owner = prog, "", "", owner
        self.setStyleSheet(f"QFrame#SetupLine {{ background: {C['panel2']}; border: 1px solid {C['edge']}; border-radius: 5px; }}")
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 9, 12, 9)
        root.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(12)
        pic = label()
        pic.setPixmap(get_icon(prog.icon, C["accent"]).pixmap(26, 26))
        pic.setFixedWidth(28)
        top.addWidget(pic)
        col = QVBoxLayout()
        col.setSpacing(1)
        name = label(prog.name)
        name.setStyleSheet("font-weight: 600; font-size: 11pt;")
        col.addWidget(name)
        col.addWidget(label(prog.why, dim=True))
        top.addLayout(col, 3)
        self.lbl = label("")
        self.lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(self.lbl, 2)
        self.cmb = QComboBox()
        self.cmb.setToolTip("Which one should be used?")
        self.cmb.activated.connect(lambda _i: owner.choose_blender(self.cmb.currentData()))
        self.cmb.hide()
        top.addWidget(self.cmb)
        self.b_get = button("Get it", lambda: self.steps.setVisible(self.steps.isHidden()), "How to get it")
        self.b_have = button("I have it already", lambda: owner.pick(prog.key), "Show me the folder")
        top.addWidget(self.b_get)
        top.addWidget(self.b_have)
        root.addLayout(top)
        self.b_get.hide()
        self.b_have.hide()
        self.steps = QWidget()
        lay = QVBoxLayout(self.steps)
        lay.setContentsMargins(40, 0, 0, 2)
        lay.setSpacing(4)
        self.b_open = button("Open the page" if prog.url.startswith("http") else "Open Steam", lambda: owner.open_page(prog.url), prog.url, primary=bool(owner.only))
        for i, text in enumerate(prog.steps):
            lay.addLayout(row(label(f"{i + 1}.  {text}."), self.b_open, stretch=0) if i == 0 else row(label(f"{i + 1}.  {text}."), stretch=0))
        self.steps.hide()
        root.addWidget(self.steps)
        self.note = label("")
        self.note.setContentsMargins(40, 0, 0, 0)
        self.note.hide()
        root.addWidget(self.note)
        self.panel = PanelRow(owner.win) if prog.key == "blender" and not owner.only else None
        if self.panel:
            root.addWidget(self.panel)
            self.panel.layout().setContentsMargins(40, 0, 0, 2)
        self.say("Looking for it")

    def say(self, text: str, color: str = "") -> None:
        self.lbl.setText(text)
        self.lbl.setStyleSheet(f"color: {color or C['dim']};" + (" font-weight: 600;" if color else ""))

    def show_state(self, path: str, note: str = "") -> None:
        self.path = path
        old = check.blender_note(path) if path and self.prog.key == "blender" else ""
        self.bad = check.trouble(self.prog.key, path, again=True)
        text = self.bad or old or check.hint(self.prog.key, path)
        self.note.setText(text)
        self.note.setStyleSheet(f"color: {BAD if self.bad else C['dim']};" if not old or self.bad else "")
        self.note.setVisible(bool(text))
        self.b_get.setText("Get a newer one" if old else "Get it")
        self.b_get.setVisible(bool(old) or not path)
        self.b_have.setVisible(not path)
        if self.panel and self.panel.exe != path:
            self.panel.show_for(path)
        if self.bad:
            self.steps.hide()
            self.b_have.setVisible(self.prog.key != "deadlock")
            self.say("Found, but mods can't go in yet" if self.prog.key == "deadlock" else "Found, but it can't be used yet", BAD)
        elif path:
            self.steps.hide()
            self.say(note or f"✓  {check.place(path)}", GOOD)
        else:
            self.steps.setVisible(bool(self._owner.only))
            self.say(note or ("Not found" if self.prog.needed else "Not here, not needed"), BAD if self.prog.needed else "")


class SetupWindow(QDialog):
    def __init__(self, win: Any, only: tuple[str, ...] = (), then: Callable[[], Any] | None = None) -> None:
        """`only`: just these, as something is waiting for them; `then` goes on with it once they are here."""
        super().__init__(win)
        self.win, self.only, self.then = win, only, then
        self.before = dict(pipe.load_manifest().get("paths") or {})
        self._busy: set[str] = set()
        self._done = False
        self.setWindowTitle("Setup")
        self.setMinimumWidth(720)
        open_size(self, 860, 360 if only else 560)
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)
        logo = label()
        logo.setPixmap(app_icon().pixmap(QSize(44, 44), self.devicePixelRatioF()))
        progs = [p for p in check.PROGRAMS if not only or p.key in only]
        head = label("Welcome! Let's see what is already on your PC." if not only and without() is None else f"For this you need {' and '.join('the ' * (p.key == 'csdk') + p.name for p in progs)}." if only else "What the studio uses on your PC")
        head.setStyleSheet("font-size: 16pt; font-weight: 600;")
        root.addLayout(row(logo, head, stretch=1))
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 6, 0)
        lay.setSpacing(8)
        self.lines = {p.key: Line(p, self) for p in progs}
        for ln in self.lines.values():
            lay.addWidget(ln)
        lay.addStretch(1)
        root.addWidget(scroll(inner), 1)
        self.lbl = label("")
        root.addWidget(self.lbl)
        self.b_link = button("Put the studio on my desktop", self._shortcut, "An icon to start the studio with")
        self.b_link.setVisible(not only and os.name == "nt" and not shortcut_place().exists())
        self.b_again = button("Check again", self._recheck, "Look again after you download or unpack it")
        self.b_again.hide()
        self.b_go = button("Continue", self.finish, primary=True)
        root.addLayout(row(self.b_link, label(""), self.b_again, self.b_go, stretch=1))
        self._later = _Later()
        self._later.found.connect(self._found)
        self.look(list(self.lines))
        QTimer.singleShot(WAIT, self, self._late)


    def look(self, keys: list[str]) -> None:
        keys = [k for k in keys if k not in self._busy]
        self._busy |= set(keys)
        later = self._later

        def tell(key: str, out: Any) -> None:
            try:
                later.found.emit(key, out)
            except RuntimeError:
                pass
        check.search(keys, dict(pipe.load_manifest().get("paths") or {}), tell)
        self._sum_up()

    def _late(self) -> None:
        """A drive that does not answer must not keep anybody waiting. What it finds later still counts."""
        for k in list(self._busy):
            if not self.lines[k].path:
                self.lines[k].show_state("")
        self._sum_up()

    def _found(self, key: str, out: dict[str, Any]) -> None:
        self._busy.discard(key)
        if self._done:
            return
        ln = self.lines[key]
        if ln.path and not out["path"]:
            return
        self._use(key, out["path"], out.get("more") or [], out.get("packed") or "")

    def _use(self, key: str, path: str, more: list[str] = (), packed: str = "") -> None:
        ln, new = self.lines[key], False
        if path:
            new = bool(store({key: path}))
        note = ""
        if key == "blender" and path:
            more = list(dict.fromkeys([*more, path]))
            ln.cmb.clear()
            for b in more:
                ln.cmb.addItem(check.blender_name(b), b)
            ln.cmb.setCurrentIndex(more.index(path))
            ln.cmb.setVisible(len(more) > 1)
            note = f"✓  {len(more)} found, using this one:" if len(more) > 1 else f"✓  {check.blender_name(path)}"
        elif not path and packed:
            note = f"{Path(packed).name} is still packed. Right-click it in Windows and choose \"Extract all\"."
        ln.show_state(path, note)
        if new:
            self.win.places_changed()
        self._sum_up()
        if self.only and all(x.path and not x.bad for x in self.lines.values()):
            QTimer.singleShot(900, self, self.finish)

    def missing(self) -> list[str]:
        return [k for k, ln in self.lines.items() if (ln.prog.needed or self.only) and not ln.path]

    def _sum_up(self) -> None:
        gone = [k for k in self.missing() if not self.lines[k].b_get.isHidden()]
        self.b_again.setVisible(bool(gone) and not self._busy)
        self.lbl.setText("  ".join(check.BY_KEY[k].needed for k in gone if check.BY_KEY[k].needed) or ("" if self._busy or self.missing() or any(x.bad for x in self.lines.values()) else "Everything you need is here."))
        self.b_go.setText("Not now" if self.only and self.missing() else "Continue" if not gone else "Continue without it" if len(gone) == 1 else "Continue without them")

    def _recheck(self) -> None:
        self.look([k for k, ln in self.lines.items() if not ln.path or ln.bad])

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == event.Type.ActivationChange and self.isActiveWindow() and not self._done:
            self.look([k for k, ln in self.lines.items() if not ln.path or ln.bad])


    def open_page(self, url: str) -> None:
        if not QDesktopServices.openUrl(QUrl(url)):
            core.tell(self, "Open it yourself", f"Windows could not open this address:\n{url}")

    def pick(self, key: str) -> None:
        if not (folder := core.pick_folder(self, f"Where is {check.BY_KEY[key].name}?")):
            return
        ln = self.lines[key]
        ln.say("Looking inside")

        def ok(got: tuple[str, str]) -> None:
            path, why = got
            if self._done:
                return
            if path:
                self._use(key, path, [ln.cmb.itemData(i) for i in range(ln.cmb.count())])
            else:
                ln.show_state(ln.path)
                self.win.error(core.ModError(why.replace(". ", ".\n", 1)))
        self.win.jobs.run(("setup", key), lambda: (p := check.meant(key, folder), "" if p else check.wrong(key, folder)), ok, light=True)

    def choose_blender(self, exe: str) -> None:
        ln = self.lines["blender"]
        ln.say("Trying it")

        def ok(works: bool) -> None:
            if self._done or ln.cmb.currentData() != exe:
                return
            if works:
                if store({"blender": exe}):
                    self.win.places_changed()
                ln.show_state(exe, "✓  It works, using this one:")
            else:
                ln.say("This one does not start. Choose another one:", BAD)
        self.win.jobs.run(("setup", "blender"), lambda: check.blender_works(exe), ok, light=True)

    def _shortcut(self) -> None:
        make_shortcut(shortcut_place())
        self.b_link.hide()
        self.lbl.setText("The studio is on your desktop now.")

    def finish(self) -> None:
        if self._done:
            return
        self._done = True
        missing = self.missing()
        if not self.only:
            remember(missing)
        self.accept()
        if self.then and (not self.only or not missing):
            self.then()

    def reject(self) -> None:
        self.finish()


__all__ = ["PanelRow", "SetupWindow", "gone", "make_shortcut", "panel_box", "panel_notes", "remember", "shortcut_place", "store", "without"]
