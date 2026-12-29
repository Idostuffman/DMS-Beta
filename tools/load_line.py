"""The lines in Deadlock's gameinfo.gi that make it read mods. A game update or Steam's file check takes them out again."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

import dmm
from kit_base import ModError, save_bytes
from kit_install import addons_enabled, deadlock_running

if TYPE_CHECKING:
    from kit_game import Game

WANTED = (("Game", "citadel/addons"), ("Mod", "citadel"), ("Write", "citadel"), ("Game", "citadel"), ("Mod", "core"), ("Write", "core"), ("Game", "core"))
KEPT = "gameinfo.before_deadlock_studio.gi"


def _err(what: str) -> ModError:
    return ModError(f"{what}\nNothing was changed. Let Steam check the game's files (right-click Deadlock, Properties, Installed Files), or start Deadlock Mod Manager once: it writes these lines too.")


def with_mods(text: str) -> str:
    """The text of gameinfo.gi with the lines in it. Only the SearchPaths block is touched, and only when it looks as expected."""
    blocks = list(re.finditer(r"^([ \t]*)SearchPaths[ \t]*(\r?\n)[ \t]*\{(.*?)^[ \t]*\}", text, re.M | re.S))
    if len(blocks) != 1:
        raise _err("The list of folders in Deadlock's file gameinfo.gi is not where the studio expects it.")
    m = blocks[0]
    end, inner = m[2], m[3]
    lines = inner.split(end)
    paths = [(i, x[1], x[2]) for i, line in enumerate(lines) if (x := re.match(r'\s*"?(\w+)"?\s+"?([^\s"]+)"?\s*(?://.*)?$', line))]
    if ("Game", "citadel/addons") in [(k, v) for _i, k, v in paths]:
        return text
    if odd := [f"{k} {v}" for _i, k, v in paths if (k, v) not in WANTED and k not in ("Game_UILanguage", "Game_Language", "Game_LowViolence")]:
        raise _err(f"Deadlock's file gameinfo.gi has a line the studio doesn't know: {odd[0]}.")
    old = [i for i, k, v in paths if (k, v) in WANTED]
    if not {("Game", "citadel"), ("Game", "core")} <= {(k, v) for _i, k, v in paths}:
        raise _err("Deadlock's file gameinfo.gi does not name the game's own folders.")
    front = re.match(r"\s*", lines[old[0]])[0]  # type: ignore[index]
    new = [line for i, line in enumerate(lines) if i not in old]
    new[old[0]:old[0]] = [f"{front}{k}\t{v}" for k, v in WANTED]
    return text[:m.start(3)] + end.join(new) + text[m.end(3):]


def _file(game: Game) -> Path:
    return game.dir / "gameinfo.gi"


def possible() -> bool:
    return dmm.installed() is None


def turn_on(game: Game) -> Path:
    """Writes the lines and keeps the file as it was. Returns the kept copy."""
    if not possible():
        raise ModError(f"{dmm.NAME} looks after this. Start Deadlock through it once; it writes the line again.")
    if deadlock_running():
        raise ModError("Deadlock is running. Close it first, then try again.")
    f, kept = _file(game), game.dir / KEPT
    try:
        raw = f.read_bytes()
        new = with_mods(raw.decode("utf-8")).encode("utf-8")
        if new == raw:
            return kept
        save_bytes(kept, raw)
        save_bytes(f, new)
    except UnicodeDecodeError:
        raise _err("Deadlock's file gameinfo.gi could not be read.") from None
    except OSError as exc:
        raise _err(f"Deadlock's file gameinfo.gi could not be changed ({exc.strerror or exc}).") from None
    return kept


def can_undo(game: Game) -> bool:
    """Only while the file is just as the studio left it: after a game update the kept copy is an old one."""
    try:
        return possible() and addons_enabled(game) and with_mods((game.dir / KEPT).read_bytes().decode("utf-8")).encode("utf-8") == _file(game).read_bytes()
    except (OSError, UnicodeDecodeError, ModError):
        return False


def undo(game: Game) -> None:
    if not can_undo(game):
        raise ModError("There is nothing to put back: gameinfo.gi was changed by the game or another program since then.")
    if deadlock_running():
        raise ModError("Deadlock is running. Close it first, then try again.")
    kept = game.dir / KEPT
    save_bytes(_file(game), kept.read_bytes())
    kept.unlink()
