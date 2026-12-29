"""Which animation to take from a file that holds several, as Blender files often do."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QListWidget, QVBoxLayout

from app import full_text


def shown(name: str) -> str:
    """An FBX file calls it "Armature|Run|BaseLayer"."""
    parts = [p for p in name.split("|") if not re.fullmatch(r"(Base ?Layer|Layer\d*)", p, re.I)]
    return parts[-1] if parts else name


def _words(text: str) -> list[str]:
    return [w.lower() for w in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+", text) if w.lower() not in ("weapon", "anim", "animation", "action")]


def fitting(names: list[str], clip: str) -> str:
    """The one that is called like the animation it is for, such as "Run" for weapon_run_n; "" when none is."""
    want = _words(Path(clip).name.split(".")[0])

    def score(name: str) -> tuple[int, int, int]:
        has = set(_words(shown(name)))
        both = has & set(want)
        return len(both), -min(map(want.index, both), default=0), -len(has - both)

    best = max(names, key=score, default="")
    return best if best and score(best)[0] else ""


def choose(parent: Any, file: str, found: list[tuple[str, float]], first: str, goal: str = "") -> str:
    """Lets the user pick; `first` is selected. "" when cancelled."""
    d = QDialog(parent)
    d.setWindowTitle("Several animations in this file")
    d.resize(420, 360)
    lay = QVBoxLayout(d)
    lay.addWidget(QLabel(f"{file} holds {len(found)} animations. Which one should {goal or 'the hero'} play?", wordWrap=True))
    lst = QListWidget()
    full_text.wrap(lst)
    names = [n for n, _s in found]
    short = [shown(n) for n in names]
    for name, label, (_n, sec) in zip(names, short, found):
        lst.addItem(f"{label if short.count(label) == 1 else name}   ({sec:.1f} seconds)")
    lst.setCurrentRow(names.index(first) if first in names else 0)
    lst.itemDoubleClicked.connect(lambda _i: d.accept())
    lay.addWidget(lst, 1)
    box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    box.button(QDialogButtonBox.StandardButton.Ok).setText("Use this one")
    box.accepted.connect(d.accept)
    box.rejected.connect(d.reject)
    lay.addWidget(box)
    return names[lst.currentRow()] if d.exec() and lst.currentRow() >= 0 else ""
