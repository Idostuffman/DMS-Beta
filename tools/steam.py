"""Where Steam keeps its games on this PC."""

from __future__ import annotations

import re
from pathlib import Path


def libraries() -> list[Path]:
    libs = {Path(p) for p in ("C:/Program Files (x86)/Steam", "C:/Program Files/Steam")}
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            libs.add(Path(winreg.QueryValueEx(k, "SteamPath")[0]))
    except (ImportError, OSError):
        pass
    for lib in list(libs):
        try:
            libs |= {Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', (lib / "steamapps/libraryfolders.vdf").read_text(encoding="utf-8", errors="replace"))}
        except OSError:
            continue
    return sorted(libs)


__all__ = ["libraries"]
