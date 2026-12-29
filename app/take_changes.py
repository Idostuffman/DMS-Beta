"""Take single changes from another project, for two people who work on one mod."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from PySide6.QtWidgets import QCheckBox, QDialog, QVBoxLayout, QWidget

import modkit
import project_zip
from app import full_text
from app import mod_core as core
from app.mod_widgets import button, label, row, scroll


class TakeChanges(QDialog):
    def __init__(self, win: Any, theirs: dict[str, Any], name: str) -> None:
        super().__init__(win)
        self.win = win
        self.rows: list[tuple[dict[str, Any], dict[str, Any] | None, Any]] = []
        self.setWindowTitle("Take changes from another project")
        self.resize(680, 560)
        self.setMinimumSize(520, 360)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(8)
        head = label(f"What \"{name}\" has and this mod does not")
        head.setStyleSheet("font-weight: 600; font-size: 11pt;")
        lay.addWidget(head)
        inner = QWidget()
        col = QVBoxLayout(inner)
        col.setContentsMargins(0, 0, 6, 0)
        col.setSpacing(6)
        found = project_zip.differences(win.studio.project, theirs)
        for e, mine in found:
            text = core.edit_label(e) + (f"  ({d})" if (d := core.edit_detail(e)) else "")
            if mine is None:
                pick: Any = QCheckBox("Take it")
                pick.setChecked(True)
            else:
                pick = full_text.FitCombo()
                pick.addItem("Keep mine", "mine")
                pick.addItem("Take theirs", "theirs")
                text += "\nYou both changed this."
                if project_zip.can_join(mine, e):
                    new, other = project_zip.shared_parts(mine, e)
                    if new or set(e.get("hide") or []) - set(mine.get("hide") or []):
                        pick.addItem("Both: add their parts to mine", "both")
                        pick.setCurrentIndex(2)
                    if other:
                        names = modkit.in_words([str(p.get("name") or "a part") for p in other])
                        pick.addItem("Both: and shared parts as they have them", "both theirs")
                        text += f"\nYou both have {names}, but not in the same way. {'It stays' if len(other) == 1 else 'They stay'} as you have {'it' if len(other) == 1 else 'them'}, unless you pick \"as they have them\" or \"Take theirs\"."
            pick.setAccessibleName(text)
            self.rows.append((e, mine, pick))
            col.addLayout(row(label(text), pick, stretch=0))
        if not found:
            col.addWidget(label("Nothing. Everything in it is in this mod already, in the same way."))
        col.addStretch(1)
        lay.addWidget(scroll(inner), 1)
        lay.addWidget(label("Undo takes all of it back in one step.", dim=True))
        go = button("Take them", self.accept, primary=True)
        go.setEnabled(bool(found))
        lay.addLayout(row(go, button("Cancel", self.reject)))

    def chosen(self) -> list[tuple[dict[str, Any], dict[str, Any] | None]]:
        """(the change as it should be, the one it replaces)"""
        out = []
        for e, mine, pick in self.rows:
            how = ("theirs" if pick.isChecked() else "mine") if isinstance(pick, QCheckBox) else pick.currentData()
            if how != "mine":
                out.append((project_zip.joined(copy.deepcopy(mine), copy.deepcopy(e), how != "both") if how.startswith("both") else copy.deepcopy(e), mine))
        return out


def run(win: Any) -> None:
    """Pick the other project, choose, and take."""
    file = core.QFileDialog.getOpenFileName(win, "The other project", str(modkit.PROJECTS), "Mod projects (*.json *.zip)")[0]
    if file:
        take_from(win, Path(file))


def take_from(win: Any, file: Path) -> None:
    def ok(got: tuple[dict[str, Any], list[dict[str, Any]]]) -> None:
        theirs, _taunts = got
        if len(theirs.get("versions") or []) > 1:
            vid = core.ask(win, "Which version?", f"\"{theirs['name']}\" has several versions. From which one?", [(v["id"], v["name"]) for v in theirs["versions"]])
            if not vid:
                return
            if vid != theirs["version_id"]:
                theirs = {**theirs, "edits": next(v["edits"] for v in theirs["versions"] if v["id"] == vid)}
        d = TakeChanges(win, theirs, theirs["name"])
        if not d.exec():
            return
        got_ = d.chosen()
        st = win.studio
        with st.one_step():
            for e, mine in got_:
                e.pop("id", None)
                if mine is not None and not mine.get("path"):
                    st.edits[st.edits.index(modkit.find_edit_id(st.project, mine["id"]))] = {**e, "id": mine["id"], "on": True}
                else:
                    modkit.put_edit(st.project, e)
        st.touch("", "")
        win.say(f"{len(got_)} change{'s' * (len(got_) != 1)} taken from \"{theirs['name']}\"." if got_ else "Nothing was taken.")
        win.look_for_missing()

    def read() -> tuple[dict[str, Any], list[dict[str, Any]]]:
        return project_zip.read(file) if file.suffix.lower() == ".zip" else (modkit.load_project(file), [])

    win.jobs.run(("import", str(file)), read, ok, busy="Reading the other project")
