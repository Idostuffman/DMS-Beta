"""Putting mods into Deadlock and taking them out. Touches only the studio's own mods."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any
import build_mod
import extract_abrams_skel
from tools import taunt_graph, taunt_heroes
from tools import taunt_studio_pipeline as pipe
from typing import TYPE_CHECKING
from kit_base import MARKER, TRIAL, ModError, NO_WINDOW, in_words
from kit_game import Game
from kit_projects import project_files
from kit_vpk import _mod_file, mod_parts, read_vpk, vpk_files

if TYPE_CHECKING:
    from kit_base import Log


TAUNT_GRAPHS = "animgraphs/dms/taunts/"


def mod_animations(game: Game) -> list[dict[str, Any]]:
    """Other mods in the game's addons folder that change animations of the game: {"name", "file", "active", "clips"}. They are only read."""
    out = []
    for p in sorted((game.dir / "addons").glob("*.vpk")):
        active = bool(re.fullmatch(r"pak\d\d_dir\.vpk", p.name))
        try:
            idx = extract_abrams_skel.read_vpk_index(p)[1]
        except Exception:  # noqa: BLE001
            continue
        clips = [f for f in idx if f.endswith(".vnmclip_c") and f in game.files]
        if clips and not is_ours(p):
            out.append({"name": re.sub(r"_dir$", "", p.stem), "file": str(p), "active": active, "clips": sorted(clips)})
    return sorted(out, key=lambda m: not m["active"])


def deadlock_running() -> bool:
    if sys.platform != "win32":
        return False
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq deadlock.exe", "/NH"], capture_output=True, text=True, errors="replace", creationflags=NO_WINDOW)
    return "deadlock.exe" in r.stdout.lower()


def install_target(game: Game, manifest: dict[str, Any] | None = None) -> Path:
    return game.dir / "addons" / f"pak{int((manifest or pipe.load_manifest()).get('vpk_slot', 50)):02d}_dir.vpk"


def mod_note(vpk: Path) -> dict[str, Any] | None:
    """What a mod made with a studio like this one says about itself. {} for a pack of the old taunt maker, None for every other mod."""
    try:
        offset, idx = extract_abrams_skel.read_vpk_index(vpk)
    except Exception:  # noqa: BLE001
        return None
    if TRIAL in idx:
        return None
    if MARKER not in idx:
        pack = any(f.startswith(TAUNT_GRAPHS) for f in idx) or "animgraphs/animgraph2/hero/abrams/abrams_playercontrol_abilities.vnmgraph_c" in idx and any(re.fullmatch(r"models/heroes_wip/abrams/clips/taunt_\w+\.vnmclip_c", f) for f in idx)
        return {} if pack else None
    try:
        d = json.loads(_mod_file(vpk, offset, idx[MARKER]))
        return d if isinstance(d, dict) and d else {"name": vpk.name}
    except (ModError, OSError, ValueError):
        return {"name": vpk.name}


def made_by_me(note: dict[str, Any] | None, known: dict[str, list[Path]] | None = None) -> bool:
    """Its project is on this computer. Others share mods made with the studio too, and those are theirs. The old taunt maker left no note."""
    return note is not None and (not note or str(note.get("project") or "") in (project_files() if known is None else known))


def is_ours(vpk: Path, project: dict[str, Any] | None = None) -> bool:
    """Made by this user, or it is the project given."""
    note = mod_note(vpk)
    return made_by_me(note) or bool(note and project and not is_other({"project": str(note.get("project") or ""), "name": str(note.get("name") or "")}, project))


def _slots(game: Game) -> list[Path]:
    return [p for p in sorted((game.dir / "addons").glob("pak*_dir.vpk")) if re.fullmatch(r"pak\d\d_dir\.vpk", p.name)]


def installed(game: Game, project: dict[str, Any] | None = None) -> list[Path]:
    """Every mod of this user in the game, whatever slot it was put in."""
    return [game.dir / "addons" / i["file"] for i in installed_info(game) if i["mine"] or project and not is_other(i, project)]


def installed_info(game: Game) -> list[dict[str, Any]]:
    """What the mods made with the studio say about themselves, also those from other people (`mine` is False then)."""
    out, now, known = [], game.version(), project_files()
    for p in _slots(game):
        if (info := mod_note(p)) is None:
            continue
        made_for = str(info.get("game") or "")
        old = made_for != now if made_for and now else p.stat().st_mtime < game.pak.stat().st_mtime
        out.append({"file": p.name, "name": str(info.get("name") or (p.name if info else "")), "project": str(info.get("project") or ""), "version_of": str(info.get("version_of") or ""), "old": old, "state": str(info.get("state") or ""), "code": str(info.get("code") or ""),
                    "author": str(info.get("author") or ""), "mine": made_by_me(info, known)})
    return out


def other_mods_of_ours(game: Game, project: dict[str, Any]) -> list[str]:
    """Names of this user's installed mods that come from another project; installing can take them out."""
    return [i["name"] or f"Taunt pack {i['file']}" for i in installed_info(game) if i["mine"] and is_other(i, project)]


def is_other(info: dict[str, Any], project: dict[str, Any]) -> bool:
    """Whether an installed mod comes from another project. A pack of the old taunt maker says nothing about itself and may be a friend's."""
    if info["project"] and project.get("id"):
        return info["project"] != project["id"]
    return info["name"] != project["name"]


def place(game: Game, project: dict[str, Any], manifest: dict[str, Any] | None = None) -> Path:
    """Where this project goes when the studio's other mods stay: over its own copy, else into its usual slot or the next free one."""
    infos = installed_info(game)
    if mine := next((i for i in infos if not is_other(i, project)), None):
        return game.dir / "addons" / mine["file"]
    dst = install_target(game, manifest)
    if not dst.exists():
        return dst
    want = int(dst.name[3:5])
    free = next((n for n in [*range(want + 1, 100), *range(want - 1, 0, -1)] if not (dst.parent / f"pak{n:02d}_dir.vpk").exists()), 0)
    if not free:
        raise ModError("All 99 places for mods are taken. Turn one off in the Mod Library first.")
    return dst.with_name(f"pak{free:02d}_dir.vpk")


def lives_beside(game: Game, project: dict[str, Any]) -> bool:
    """This project and another one of this user are both in Deadlock, as chosen before."""
    who = [is_other(i, project) for i in installed_info(game) if i["mine"] or not is_other(i, project)]
    return True in who and False in who


def taunts_installed(game: Game, whose: str = "mine") -> bool:
    """`whose`: "mine", or "any" for those of other people too."""
    return any(f.startswith(TAUNT_GRAPHS) or re.fullmatch(r"models/heroes_wip/\w+/clips/taunt_\w+\.vnmclip_c", f) for i in installed_info(game) if i["mine"] or whose == "any"
               for f in vpk_files(game.dir / "addons" / i["file"]))


def addons_enabled(game: Game) -> bool:
    try:
        return bool(re.search(r"^\s*Game\s+citadel/addons\b", (game.dir / "gameinfo.gi").read_text(errors="replace"), re.M | re.I))
    except OSError:
        return False


def conflicts(game: Game, files: set[str], keep: dict[str, Any] | None = None, project: dict[str, Any] | None = None) -> dict[str, list[str]]:
    """Other installed mods that change the same files. The game takes the pak with the lowest number. `keep`: the project that is"""
    out: dict[str, list[str]] = {}
    ours, own = target(game, project), installed(game, project)
    if keep:
        ours, own = place(game, keep), [game.dir / "addons" / i["file"] for i in installed_info(game) if not is_other(i, keep)]
    files = files - {MARKER}
    for p in sorted((game.dir / "addons").glob("pak*_dir.vpk")):
        if p == ours or p in own or not re.fullmatch(r"pak\d\d_dir\.vpk", p.name):
            continue
        try:
            both = sorted(files & set(extract_abrams_skel.read_vpk_index(p)[1]))
        except Exception:
            continue
        if both:
            out[p.name] = both
    return out


def shared_names(game: Game, files: list[str]) -> list[str]:
    """Files that two mods change, in words. Taunts change one graph for each hero, and those have nearly the same name."""
    of = {}
    if any(f.startswith("animgraphs/") for f in files):
        of = {taunt_graph.place(game, h) + "_c": h["name"] for h in game.heroes()}
    heroes = [name for f, name in of.items() if f in files]
    rest = ["the taunt wheel" if "radial_commswheel" in f else Path(f).name.split(".")[0] if f.startswith("scripts/") else Path(f).name for f in files if f not in of]
    return [*([f"the moves of {taunt_heroes.and_words(heroes)}"] if heroes else []), *dict.fromkeys(rest)]


def target(game: Game, project: dict[str, Any] | None = None, manifest: dict[str, Any] | None = None) -> Path:
    """The slot from Settings. When another mod is in it, as after two mods traded places in the Mod Library: where the project is already, or a free one."""
    dst = install_target(game, manifest)
    return place(game, project, manifest) if project and dst.exists() and not is_ours(dst, project) else dst


def check_install(game: Game, manifest: dict[str, Any] | None = None, project: dict[str, Any] | None = None) -> Path:
    """Where the mod goes; stops when it can't go there."""
    if deadlock_running():
        raise ModError("Deadlock is running and keeps its mod files open. Close it, then install again.")
    dst = target(game, project, manifest)
    if dst.exists() and not is_ours(dst, project):
        raise ModError(f"{dst.name} belongs to another mod, so nothing was changed. Choose a different slot in Settings.")
    return dst


def install(vpk: Path, log: Log = print, game: Game | None = None, manifest: dict[str, Any] | None = None, keep: dict[str, Any] | None = None,
            project: dict[str, Any] | None = None) -> Path:
    """`project`: the one this is. `keep`: the same, when this user's other mods stay in the game; without it they are taken out. Mods of others always stay."""
    import dmm
    dmm.hands_off()
    game = game or Game()
    if keep:
        if deadlock_running():
            raise ModError("Deadlock is running and keeps its mod files open. Close it, then install again.")
        dst = place(game, keep, manifest)
        stale = [game.dir / "addons" / i["file"] for i in installed_info(game) if not is_other(i, keep)]
    else:
        dst, stale = check_install(game, manifest, project), installed(game, project)
    read_vpk(vpk)
    tmp = dst.with_suffix(".tmp")
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(vpk, tmp)
        os.replace(tmp, dst)
        log(f"Installed as {dst}")
        for old in stale:
            if old != dst:
                _take_out(game, old)
                log(f"{old.name} is in the recycle bin now.")
        cfg = build_mod.DIST_DIR / "abrams_taunts.cfg"
        names = extract_abrams_skel.read_vpk_index(dst)[1]
        if cfg.exists() and "scripts/ping_wheel_messages.vdata_c" in names:
            (game.dir / "cfg").mkdir(exist_ok=True)
            shutil.copy2(cfg, game.dir / "cfg" / "abrams_taunts.cfg")
        if src_project := (keep or project):
            import hud
            hud.install_fonts(game, src_project, keep=bool(keep), log=log)
    except OSError as exc:
        raise ModError(f"The mod could not be copied into the game. Is {dst.name} open in another program, or is the disk full?\n({exc})") from None
    finally:
        tmp.unlink(missing_ok=True)
    if not addons_enabled(game):
        log("Deadlock does not load mods yet: gameinfo.gi has no \"Game citadel/addons\" line. Start Deadlock Mod Manager once; it adds it.")
    for name, both in conflicts(game, set(names), keep, project).items():
        wins = name < dst.name
        log(f"{name} also changes {in_words(shared_names(game, both), 8)}. "
            + ("It loads first, so its version shows. Turn that mod off to see yours." if wins else "Yours is used."))
    return dst


def to_bin(files: list[Path]) -> None:
    """Into the recycle bin, so that nothing is lost for good."""
    from PySide6.QtCore import QFile
    for p in files:
        if p.exists() and not QFile.moveToTrash(str(p)):
            raise ModError(f"{p.name} could not be moved to the recycle bin. Is it open in another program?")


def _take_out(game: Game, vpk: Path) -> None:
    """A mod with all its pieces, out of the game."""
    import dmm
    dmm.hands_off()
    to_bin(mod_parts(vpk)[::-1])


def uninstall(log: Log = print, game: Game | None = None, only: dict[str, Any] | None = None) -> bool:
    """`only`: just this project's mod; without it all of this user. Mods of other people stay in any case."""
    import dmm
    dmm.hands_off()
    game = game or Game()
    found = [game.dir / "addons" / i["file"] for i in installed_info(game) if not is_other(i, only)] if only else installed(game)
    if not found:
        log("The mod is not installed.")
        return False
    if deadlock_running():
        raise ModError("Deadlock is running. Close it, then uninstall.")
    for p in found:
        _take_out(game, p)
    if not taunts_installed(game, "any"):
        (game.dir / "cfg" / "abrams_taunts.cfg").unlink(missing_ok=True)
    import hud
    hud.remove_fonts(game, only=only)
    log(f"Removed {', '.join(p.name for p in found)}. Your other mods were not touched.")
    return True
