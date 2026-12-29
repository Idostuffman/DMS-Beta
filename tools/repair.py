"""After an update of the game: which changes of a project have lost what they change, and what can be done about it."""

from __future__ import annotations

import gzip
from collections import defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import TYPE_CHECKING, Any

import hud
import modkit
import world

if TYPE_CHECKING:
    from modkit import Game


@dataclass
class Broken:
    edit: str
    name: str
    why: str
    moved: str = ""
    moves: dict[str, str] = field(default_factory=dict)
    only: tuple[str, ...] = ()

    @property
    def then(self) -> str:
        """What mending does."""
        if self.only[:1] == ("inside",):
            return "They will follow." if self.moves else "The rest of it still works."
        return "It will follow." if self.moved else "The map gets its own sky again." if self.only[:1] == ("sky",) else "It will be switched off."


def _snapshot(version: str) -> Path:
    return modkit.IMPORTS / "game_files" / f"{version}.txt.gz"


def remember(game: Game) -> None:
    """Keep the names of the game's files, so that after an update it is clear which ones are new. Of the last three versions."""
    f = _snapshot(game.version() or "0")
    if f.exists():
        return
    modkit.save_bytes(f, gzip.compress("\n".join(sorted(game.files)).encode(), 6))
    for old in sorted(f.parent.glob("*.txt.gz"), key=lambda p: -p.stat().st_mtime)[3:]:
        old.unlink(missing_ok=True)


def _before(game: Game) -> frozenset[str]:
    """The game's files before its last update; empty when the studio did not see that version."""
    if "_before_update" not in game.__dict__:
        now = _snapshot(game.version() or "0")
        old = sorted((f for f in now.parent.glob("*.txt.gz") if f != now), key=lambda p: -p.stat().st_mtime) if now.parent.is_dir() else []
        try:
            game.__dict__["_before_update"] = frozenset(gzip.decompress(old[0].read_bytes()).decode().split("\n")) if old else frozenset()
        except (OSError, EOFError, ValueError):
            game.__dict__["_before_update"] = frozenset()
    return game.__dict__["_before_update"]


def _elsewhere(game: Game, path: str) -> str:
    """Where the game keeps this file now, when it was just moved to another folder; "" when that is not certain."""
    name, folder = Path(path).name, path.split("/")[0]
    if not game.__dict__.get("_by_name"):
        by: dict[str, list[str]] = defaultdict(list)
        for f in game.files:
            by[f.rsplit("/", 1)[-1]].append(f)
        game.__dict__["_by_name"] = by
    found = [f for f in game.__dict__["_by_name"].get(name, []) if f.split("/")[0] == folder]
    if len(found) == 1:
        return found[0]
    before = _before(game)
    if path in before:
        found = [f for f in found if f not in before]
    who = path.split("/")[2] if path.startswith("models/heroes") and path.count("/") > 2 else ""
    found = [f for f in found if not who or who in f.split("/")]
    if len(found) < 2 or path not in before:
        return found[0] if len(found) == 1 else ""
    near = sorted(found, key=lambda f: -SequenceMatcher(None, path.split("/"), f.split("/")).ratio())
    ratio = lambda f: SequenceMatcher(None, path.split("/"), f.split("/")).ratio()  # noqa: E731
    return near[0] if ratio(near[0]) > ratio(near[1]) else ""


def _inside(game: Game, e: dict[str, Any]) -> tuple[dict[str, str], list[str]]:
    """Files of a merged mod at places the game does not use any more: (old -> new place, those that were not found)."""
    import mod_library
    before, moved, lost = _before(game), {}, []
    for f in modkit.vpk_files(modkit.source_path(e["file"])):
        if f == modkit.MARKER or f in (e.get("moves") or {}) or f in game.files or not (f in before or mod_library._was_the_games(f)):
            continue
        if to := _elsewhere(game, f):
            moved[f] = to
        else:
            lost.append(f)
    return moved, sorted(lost)


def check(game: Game, project: dict[str, Any]) -> list[Broken]:
    """Changes that are on but can't work with the game as it is now."""
    out = []
    for e in project["edits"]:
        if not e.get("on", True):
            continue
        name = modkit.describe(e, game)
        gone = lambda f: bool(f) and not modkit.import_path(f).exists()  # noqa: E731
        for p in (e.get("parts") or []) if e["type"] == "model" else []:
            if not p.get("on", True):
                continue
            if f := next((f for f in (p.get("picture"), (p.get("model") or {}).get("file")) if gone(f)), ""):
                out.append(Broken(e["id"], f"{name}, {p.get('name') or 'a part'}", f"Your file {Path(f).name} is gone.", only=("part", p["id"])))
                continue
            for f in dict.fromkeys(q["file"] for q in p.get("prints") or [] if q.get("on", True) and gone(q.get("file"))):
                out.append(Broken(e["id"], f"{name}, picture on {p.get('name') or 'a part'}", f"Your file {Path(f).name} is gone.", only=("print", p["id"], f)))
        lost = next(filter(gone, _files(e)), "")
        if e["type"] == "world":
            for k, how in (e.get("sky") or {}).items():
                if how.get("from") and how["from"] not in game.files and k in world.PLACES:
                    out.append(Broken(e["id"], f"{name}, sky of the {world.PLACES[k][0].lower()}", "The game does not have this sky any more.", only=("sky", k)))
        if lost:
            out.append(Broken(e["id"], name, f"Your file {Path(lost).name} is gone."))
        elif e["type"] in ("material", "image", "model", "animation", "sound"):
            if e["path"] not in game.files:
                to = _elsewhere(game, e["path"])
                out.append(Broken(e["id"], name, "The game keeps it in another place now." if to else "It was not found in its place in the game any more.", to))
        elif e["type"] == "vpk":
            try:
                moves, gone_ = _inside(game, e)
            except modkit.ModError as exc:
                out.append(Broken(e["id"], name, str(exc)))
                continue
            if moves:
                out.append(Broken(e["id"], name, f"The game keeps {len(moves)} of the things it changes in another place now.", moves=moves, only=("inside",)))
            if gone_ and set(gone_) - set(e.get("gone") or []):
                out.append(Broken(e["id"], name, f"{len(gone_)} of the things it changes are not in the game any more, so they do nothing. Ask its author for a newer version.", only=("inside", *gone_)))
        elif e["type"] == "hud":
            try:
                hud.sheets(game, e)
            except modkit.ModError as exc:
                out.append(Broken(e["id"], name, str(exc)))
        elif e["type"] == "soundevent":
            try:
                modkit.event_row(game, e)
            except (modkit.ModError, KeyError, StopIteration):
                out.append(Broken(e["id"], name, "The game does not have this sound any more."))
        elif e["type"] == "effect" and not any(h["id"] == e["path"].split("/")[0] for h in game.heroes()):
            out.append(Broken(e["id"], name, "The game does not have this hero any more."))
    return out


def _files(e: dict[str, Any]) -> list[str]:
    """The user's own files behind a change."""
    t = e.get("taunt") or {}
    src = (t.get("base") or {}).get("src") if isinstance(t.get("base"), dict) else None
    if e.get("type", "animation") == "animation" and e.get("scene"):
        return _files(src) if src else []
    under = [f for m in (e.get("under") or {}).values() for f in (m.get("textures") or {}).values()]
    out = [e.get("file"), e.get("clip"), t.get("import_anim_path"), *(e.get("textures") or {}).values(), *(s.get("file") for s in e.get("sounds") or []), *under, *(_files(src) if src else [])]
    return [f for f in out if isinstance(f, str) and f]


def mend(project: dict[str, Any], broken: list[Broken]) -> tuple[list[str], list[str]]:
    """Point moved ones to their new place and switch the others off. (names mended, names switched off)"""
    good, off = [], []
    by = {e["id"]: e for e in project["edits"]}
    for b in broken:
        if not (e := by.get(b.edit)):
            continue
        if b.only[:1] == ("inside",):
            if b.moves:
                e["moves"] = {**(e.get("moves") or {}), **b.moves}
                good.append(b.name)
            else:
                e["gone"] = list(b.only[1:])
        elif b.only[:1] == ("sky",):
            (e.get("sky") or {}).get(b.only[1], {}).pop("from", None)
            e["sky"] = {k: v for k, v in (e.get("sky") or {}).items() if v}
            if not any(e.get(k) for k in ("light", "sky", "textures")):
                e["on"] = False
            off.append(b.name)
        elif b.only:
            for p in e.get("parts") or []:
                if p.get("id") == b.only[1]:
                    for x in [p] if b.only[0] == "part" else [q for q in p.get("prints") or [] if q.get("file") == b.only[2]]:
                        x["on"] = False
            off.append(b.name)
        elif b.moved and not modkit.find_edit(project, e["type"], b.moved):
            for part in (e.get("taunt"), e.get("scene")):
                _follow(part, e["path"], b.moved)
            e["path"] = b.moved
            good.append(b.name)
        else:
            e["on"] = False
            off.append(b.name)
    return good, off


def _follow(x: Any, old: str, new: str) -> None:
    if isinstance(x, dict):
        if x.get("path") == old:
            x["path"] = new
        for v in x.values():
            _follow(v, old, new)
    elif isinstance(x, list) and x and isinstance(x[0], (dict, list)):
        for v in x:
            _follow(v, old, new)


__all__ = ["Broken", "check", "mend", "remember"]
