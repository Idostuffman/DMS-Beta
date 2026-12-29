"""Asks at the first start of an installed studio whether the mods of an older studio folder should come along."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog, QFileDialog, QProgressBar, QVBoxLayout

from app import mod_core as core
from app.mod_widgets import label
from tools import move_in, places


class _Busy(QDialog):
    """A line of text while something runs beside the window."""

    said, ended = Signal(str), Signal(object, object)

    def __init__(self, parent: Any, text: str) -> None:
        super().__init__(parent)
        self.setWindowTitle(core.APP_NAME)
        self.setMinimumWidth(460)
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        self.lbl = label(text)
        root.addWidget(self.lbl)
        bar = QProgressBar()
        bar.setRange(0, 0)
        root.addWidget(bar)
        self.out: Any = None
        self.exc: BaseException | None = None
        self.said.connect(self.lbl.setText)
        self.ended.connect(self._end)

    def reject(self) -> None:
        pass

    def _end(self, out: Any, exc: Any) -> None:
        self.out, self.exc = out, exc
        self.accept()

    def work(self, job: Callable[[Callable[[str], None]], Any]) -> Any:
        def run() -> None:
            out, bad = None, None
            try:
                out = job(self.said.emit)
            except BaseException as exc:  # noqa: BLE001
                bad = exc
            self.ended.emit(out, bad)
        threading.Thread(target=run, daemon=True).start()
        self.exec()
        if self.exc:
            raise self.exc
        return self.out


def ask_once() -> None:
    old = move_in.unfinished()
    if not old:
        if move_in.done_file().exists() or move_in.projects_in(places.HOME):
            return
        try:
            old = _Busy(None, "Just a moment. I look for mods you made before.").work(lambda _say: move_in.find())
        except OSError:
            old = None
    if not old:
        move_in.note(none=True)
        return
    n = len(move_in.projects_in(old))
    while True:
        what, them = (f"are {n} mods", "them") if n > 1 else ("is one mod", "it") if n else ("are taunts or files you made before", "them")
        go = core.ask(None, "Your mods from before were found", f"In the folder {old} {what}.\n\nShould I copy {them} here? The old folder stays as it is. "
                      "After that, make your changes only here: they don't go back into the old folder.", [("copy", "Copy my mods"), ("no", "Start without them")])
        if go != "copy":
            if go == "no":
                move_in.note(no=str(old))
            return
        if bring(None, old):
            return


def bring(parent: Any, old: Path) -> bool:
    try:
        got = _Busy(parent, "Copying your mods").work(lambda say: move_in.bring(old, say))
    except Exception as exc:  # noqa: BLE001
        core.show_error(parent, exc)
        return False
    parts = [f"{got[k]} {one}{'s' if got[k] != 1 else ''}" for k, one in (("mods", "mod"), ("taunts", "taunt"), ("scenes", "saved animation")) if got[k]]
    text = (" and ".join([", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts) + (" was" if sum(got[k] for k in ("mods", "taunts", "scenes")) == 1 else " were") + " copied." if parts
            else "Your files from there were copied." if got["files"] else "Everything from there was here already.")
    text += " The first start of a hero takes a little longer, because the working files are made again."
    if got["damaged"]:
        text += "\n\nThe list of your taunts there is damaged and could not be read. A copy of it is in the folder of your files."
    if got["left"]:
        text += f"\n\n{got['left']} saved animation{'s lie' if got['left'] != 1 else ' lies'} in other folders in there. {'They stay' if got['left'] != 1 else 'It stays'} where {'they are' if got['left'] != 1 else 'it is'}. The Animation Editor can open {'them' if got['left'] != 1 else 'it'} from there."
    core.tell(parent, "Your mods are here", text)
    return True


def pick(parent: Any) -> bool:
    """From the settings: the same, with a folder of the user's choice."""
    f = QFileDialog.getExistingDirectory(parent, "The folder of the older studio")
    return bool(f) and bring(parent, Path(f))
