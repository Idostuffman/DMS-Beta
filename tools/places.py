"""Where the program lies, and where the user's own things lie."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

PROGRAM = Path(__file__).resolve().parents[1]
INSTALLED = (PROGRAM / "installed.json").is_file()


def _home() -> Path:
    if to := os.environ.get("DMS_HOME"):
        return Path(to).resolve()
    if INSTALLED:
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "DeadlockStudio"
    return PROGRAM


HOME = _home()
OWN = HOME != PROGRAM
CACHE = HOME / "cache" if OWN else PROGRAM / "tools" / "cache"
STATE = HOME / "settings" if OWN else CACHE / "modkit"
SKELETON = HOME / "abrams_skeleton.json" if OWN else PROGRAM / "tools" / "abrams_skeleton.json"


def prepare() -> None:
    """The folders of an installed studio, before anything reads them."""
    if OWN:
        for d in (HOME, CACHE, STATE):
            d.mkdir(parents=True, exist_ok=True)
        if not SKELETON.exists():
            shutil.copyfile(PROGRAM / "tools" / "abrams_skeleton.json", SKELETON)


prepare()
