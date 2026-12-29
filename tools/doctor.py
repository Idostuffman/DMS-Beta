"""Looks by itself for the usual reasons why something doesn't work: the checks behind the help pages (help/problems.json names them by key)."""

from __future__ import annotations

import ctypes
import json
import re
import shutil
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, NamedTuple

import dmm
import kit_vpk
import load_line
import model_check
import modkit
from kit_base import ModError, in_words
from tools import places, setup_check, taunt_studio_pipeline as pipe

if TYPE_CHECKING:
    from modkit import Game

NAMED = re.compile(r"pak\d\d_dir\.vpk", re.I)
TURNED_OFF = re.compile(r"(?:off\d*|\d+)_pak\d\d(?:-.+)?_(?:dir|\d{3})\.vpk", re.I)
STOPS_MATCHES = ("Engine2", "MaterialSystem2", "NetworkSystem", "Particles", "RenderSystem", "SceneSystem", "WorldRenderer")


class Result(NamedTuple):
    state: str
    text: str
    fix: str = ""
    do: str = ""


@dataclass
class About:
    """What the checks look at. `game` is None when Deadlock was not found."""
    game: Any = None
    project: dict[str, Any] = field(default_factory=dict)
    manifest: dict[str, Any] = field(default_factory=dict)


CHECKS: dict[str, Callable[[About], Result]] = {}


def _check(fn: Callable[[About], Result]) -> Callable[[About], Result]:
    CHECKS[fn.__name__] = fn
    return fn


def run(key: str, about: About) -> Result:
    if key not in CHECKS:
        return Result("unknown", "This studio has no such check.")
    if about.game is None and key not in ("programs", "blender", "tools_open", "disk", "sources"):
        if pipe.check_paths_health(about.manifest)["deadlock_ok"]:
            return Result("unknown", "The studio has not read Deadlock's files yet, so this could not be checked.", "Open this page again from the main window in a moment.")
        return Result("bad", "Deadlock was not found on this PC, so nothing in it can be checked.", "Choose its folder in the setup.", "setup")
    try:
        return CHECKS[key](about)
    except (ModError, OSError, ValueError, KeyError, IndexError) as exc:
        return Result("unknown", f"This could not be checked ({str(exc).splitlines()[0] if str(exc) else type(exc).__name__}).")


@_check
def programs(a: About) -> Result:
    """Deadlock and the CSDK are found and can be used."""
    ok, paths = pipe.check_paths_health(a.manifest), a.manifest.get("paths") or {}
    if lost := [n for n, k in (("Deadlock", "deadlock_ok"), ("the CSDK", "csdk_ok")) if not ok[k]]:
        return Result("bad", f"{in_words(lost)[:1].upper()}{in_words(lost)[1:]} {'was' if len(lost) == 1 else 'were'} not found.", "The setup looks for it and shows how to get it.", "setup")
    for key, path in (("csdk", paths.get("csdk_root_dir", "")), ("deadlock", paths.get("deadlock_citadel_dir", ""))):
        if key == "deadlock" and dmm.installed():
            continue
        if why := setup_check.trouble(key, str(path), again=True):
            return Result("bad", *why.partition("\n")[::2], "setup")
    return Result("good", "Deadlock and the CSDK are there, and the studio can write where it has to.")


@_check
def blender(a: About) -> Result:
    exe = (a.manifest.get("paths") or {}).get("blender_exe", "")
    if not exe or not Path(exe).exists():
        return Result("note", "Blender is not set up. Most model files need it, such as FBX, OBJ, STL and .blend. A plain GLB works without it.", "Choose Blender in the setup, or export the model as GLB.", "setup")
    v = setup_check.blender_version(exe)
    return Result("good", f"The studio uses Blender {'.'.join(map(str, v))}." if v and v != (0,) else "Blender is there, but does not say which version it is.",
                  "A file from a newer Blender than this one can't be opened. Choose the newer Blender in the setup, or open the file in the newer one and export it as GLB, FBX or DMX.", "setup")


@_check
def disk(a: About) -> Result:
    low = {str(p.anchor): shutil.disk_usage(p).free for p in (places.HOME, Path((a.manifest.get("paths") or {}).get("csdk_root_dir") or places.HOME)) if p.exists()}
    full = [f"{d} has {n / (1 << 30):.1f} GB left" for d, n in low.items() if n < 3 << 30]
    return Result("bad", f"The disk is nearly full: {in_words(full)}.", "Make some room, then try again.") if full else Result("good", "There is enough room on the disk.")


def _running() -> list[Path]:
    """The program files of everything that runs and may be seen."""
    if sys.platform != "win32":
        return []
    k, out = ctypes.WinDLL("kernel32", use_last_error=True), []
    k.OpenProcess.restype = ctypes.c_void_p
    ids, got = (ctypes.c_ulong * 8192)(), ctypes.c_ulong()
    ctypes.WinDLL("psapi").EnumProcesses(ids, ctypes.sizeof(ids), ctypes.byref(got))
    for pid in ids[:got.value // 4]:
        if h := k.OpenProcess(0x1000, False, pid):
            text, size = ctypes.create_unicode_buffer(1024), ctypes.c_ulong(1024)
            if k.QueryFullProcessImageNameW(ctypes.c_void_p(h), 0, text, ctypes.byref(size)):
                out.append(Path(text.value))
            k.CloseHandle(ctypes.c_void_p(h))
    return out


@_check
def tools_open(a: About) -> Result:
    """Valve's tools; Deadlock lets nobody into a match while they run."""
    top = str((a.manifest.get("paths") or {}).get("csdk_root_dir") or "?").lower().replace("/", "\\").rstrip("\\") + "\\"
    names = sorted({p.name for p in _running() if str(p).lower().startswith(top)})
    cs2 = any(p.name.lower() == "cs2.exe" and not str(p).lower().startswith(top) for p in _running())
    if not names and not top[:1].isalpha():
        return Result("unknown", "The studio doesn't know where the CSDK is, so it can't tell whether Valve's creator tools are open.", "If they are, close them, then queue again. Everybody in your party has to do that.")
    if names:
        return Result("bad", f"The creator tools are open: {in_words(names)}.", "Close them, then queue again. Everybody in your party has to do that.")
    if cs2:
        return Result("note", "Counter-Strike 2 is open. If that is its Workshop Tools, Deadlock may count it as creator tools.", "Close it, then queue again.")
    return Result("good", "No creator tools are open on this PC. If you play in a party, the others have to look too.")


@_check
def loads(a: About) -> Result:
    (a.game.dir / "gameinfo.gi").read_bytes()
    if modkit.addons_enabled(a.game):
        return Result("good", "Deadlock is set up to load mods.")
    what = "Deadlock doesn't load mods now: the line \"Game citadel/addons\" is missing in its file gameinfo.gi. A game update or Steam's file check takes it out."
    if dmm.installed():
        return Result("bad", what, f"Start Deadlock through {dmm.NAME} once. It writes the line again.")
    return Result("bad", what, "The studio can write it again. It keeps a copy of the file, so you can take that back.", "load_line")


@_check
def matches(a: About) -> Result:
    """Whether the load settings could keep the user out of matches. There is no original to compare with."""
    return Result("unknown", f"Deadlock also refuses when one of these parts of gameinfo.gi was changed: {', '.join(STOPS_MATCHES)}. The lines that load mods are not among them. The studio never touches these parts, but it can't tell whether something else did.",
                  "If you ever put in a file for better performance, let Steam check the game's files: right-click Deadlock, Properties, Installed Files, Verify. After that, mods have to be turned on again.")


@_check
def running(a: About) -> Result:
    if not modkit.deadlock_running():
        return Result("good", "Deadlock is closed, so it reads all mods at its next start.")
    return Result("note", "Deadlock is open. It only reads mods while it starts.", "Close it and start it again if you put the mod in or turned it on since then.")


def _addons(game: Game) -> Path:
    return game.dir / "addons"


@_check
def names(a: About) -> Result:
    """Files that Deadlock overlooks without a word."""
    top, heads = _addons(a.game), []
    if not top.is_dir():
        return Result("bad", f"There is no folder for mods: {top}", f"{dmm.NAME} makes it when you turn on a mod." if dmm.installed() else f"{dmm.button()} makes it.")
    deep = sorted(p for p in top.glob("*/**/*.vpk") if p.relative_to(top).parts[0] != "maps")
    managed = bool(dmm.installed())
    for p in sorted(top.glob("*.vpk")):
        off = managed and re.match(r"\d+_", p.name)
        if not NAMED.fullmatch(p.name) and not re.fullmatch(r"pak\d\d_\d{3}\.vpk", p.name, re.I) and not off and not TURNED_OFF.fullmatch(p.name):
            heads.append(p.name)
    if deep:
        return Result("bad", f"These mods are in a folder of their own, where Deadlock doesn't look: {in_words([str(p.relative_to(top)) for p in deep], 4)}.",
                      f"Add them in {dmm.NAME} ({dmm.ADD})." if managed else "Add them with the Mod Library, or move the files straight into the addons folder.", "" if managed else "library")
    if heads:
        return Result("bad", f"Deadlock only reads mods called pak01_dir.vpk to pak99_dir.vpk. It overlooks {in_words(heads, 4)}.",
                      f"Add them in {dmm.NAME} ({dmm.ADD})." if managed else "Add them with the Mod Library. It gives each one a free number.", "" if managed else "library")
    return Result("good", "All mods in Deadlock's folder have names that it reads.")


def _mine(a: About) -> list[tuple[Path, dict[str, Any]]]:
    """Files of the open project in the game, also those turned off."""
    top = _addons(a.game)
    out = [(p, n) for p in sorted(top.glob("*_dir.vpk")) if (n := modkit.mod_note(p)) and a.project]
    return [(p, n) for p, n in out if not modkit.is_other({"project": str(n.get("project") or ""), "name": str(n.get("name") or "")}, a.project)]


@_check
def placed(a: About) -> Result:
    """The open project is in the game, turned on, and made for this version of it."""
    name, mine, managed = a.project.get("name", "This mod"), _mine(a), bool(dmm.installed())
    if not mine:
        return Result("bad", f"\"{name}\" is not in Deadlock.", f"Press {dmm.button()}, then add the zip in {dmm.NAME}: {dmm.ADD}." if managed else f"Press {dmm.button()}.", "build")
    on = [(p, n) for p, n in mine if NAMED.fullmatch(p.name)]
    if not on:
        return Result("bad", f"\"{name}\" is there, but turned off.", f"Turn it on in {dmm.NAME}." if managed else "Turn it on in the Mod Library.", "" if managed else "library")
    if (made := str(on[0][1].get("game") or "")) and (now := a.game.version()) and made != now:
        return Result("bad", f"\"{name}\" in Deadlock was made for an earlier version of the game.", f"Press {dmm.button()}" + (f" and replace the mod in {dmm.NAME}." if managed else "."), "build")
    return Result("good", f"\"{name}\" is in Deadlock as {on[0][0].name} and turned on.")


@_check
def hidden(a: About) -> Result:
    """A mod with a lower number that changes the same files wins."""
    if not (on := [p for p, _n in _mine(a) if NAMED.fullmatch(p.name)]):
        return Result("skip", "The mod is not in Deadlock, so no other mod can hide it.")
    ours = on[0]
    files = set(kit_vpk.vpk_files(ours)) - {modkit.MARKER}
    called = {i["file"]: i["name"] for i in modkit.installed_info(a.game) if i["name"]}
    over = []
    for p in sorted(_addons(a.game).glob("pak*_dir.vpk")):
        if not NAMED.fullmatch(p.name) or p.name.lower() >= ours.name.lower():
            continue
        try:
            both = files & set(kit_vpk.vpk_files(p))
        except Exception:  # noqa: BLE001
            continue
        if both:
            over.append(f"{f'{chr(34)}{called[p.name]}{chr(34)} ({p.name})' if p.name in called else p.name}, {len(both)} file{'s' * (len(both) > 1)}")
    if over:
        return Result("bad", f"Another mod changes the same things, and Deadlock reads it first: {in_words(over, 4)}.",
                      f"Turn it off in {dmm.NAME}, or change the order there." if dmm.installed() else "Turn it off in the Mod Library, or let yours win there.", "" if dmm.installed() else "library")
    return Result("good", "No other mod hides yours.")


@_check
def strangers(a: About) -> Result:
    """Files that DMM doesn't know, because they were copied in by hand."""
    if not dmm.installed():
        return Result("skip", f"{dmm.NAME} is not installed on this PC.")
    known: set[str] = set()
    try:
        for m in json.loads((_addons(a.game) / ".dmm.json").read_text(encoding="utf-8")).get("mods", {}).values():
            known |= {str(n).lower() for k in ("currentVpks", "disabledVpks") for n in m.get(k) or []}
    except FileNotFoundError:
        return Result("unknown", f"{dmm.NAME} has not written its list yet.", "Start it once.")
    odd = [p.name for p in sorted(_addons(a.game).glob("pak*_dir.vpk")) if NAMED.fullmatch(p.name) and p.name.lower() not in known]
    if not odd:
        return Result("good", f"{dmm.NAME} knows every mod in Deadlock's folder.")
    called = {i["file"]: i["name"] for i in modkit.installed_info(a.game) if i["name"]}
    return Result("bad", f"{dmm.NAME} doesn't know {in_words([f'{n} ({called[n]})' if n in called else n for n in odd], 5)}. They were most likely copied in by hand.",
                  f"Move them out of the folder to a place of your own, then add them there: {dmm.ADD}. The studio leaves this folder alone while {dmm.NAME} looks after it.", "addons")


@_check
def sources(a: About) -> Result:
    import project_zip
    if not a.project.get("edits"):
        return Result("skip", "This mod is still empty.")
    if lost := project_zip.missing(a.project):
        return Result("bad", f"The mod needs files that are gone: {in_words([Path(f).name for f in lost], 5)}.", "Import them again under the same name.")
    return Result("good", "Every file that the mod needs is there.")


def _built(a: About) -> tuple[Path | None, dict[str, bytes]]:
    """The newest finished file of the open project."""
    title = modkit.file_name(a.project.get("name") or "?")
    at = [p for p, _n in _mine(a)] + [p for p in (modkit.build_mod.DIST_DIR / "For Deadlock Mod Manager" / f"{title}.zip",) if p.is_file()]
    if not at:
        return None, {}
    new = max(at, key=lambda p: p.stat().st_mtime)
    if new.suffix.lower() != ".zip":
        return new, modkit.read_vpk(new)
    import tempfile
    files: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="dms_doctor_") as d, zipfile.ZipFile(new) as z:
        for n in z.namelist():
            if n.lower().endswith("_dir.vpk"):
                (to := Path(d) / Path(n).name).write_bytes(z.read(n))
                files.update(modkit.read_vpk(to))
    return new, files


@_check
def models(a: About) -> Result:
    """Links to the animations, camera, cloth, and red spots, in the file that was really built."""
    if not any(e.get("on", True) and e["type"] in ("model", "vpk", "file") for e in a.project.get("edits") or []):
        return Result("skip", "This mod changes no model.")
    at, files = _built(a)
    if at is None:
        return Result("unknown", "The mod was not built yet, so there is no finished model to look at.", f"Press {dmm.button()} first, or More and then Build only. The build looks at every model by itself.", "build")
    found = [f for got in model_check.check(a.game, files).values() for f in got if f.state != "ok"]
    if found:
        worst = next((f for f in found if f.state == "fix"), found[0])
        return Result("bad", " ".join(dict.fromkeys(f.text for f in found[:4])), worst.fix or "Build the mod again.", "page:models")
    return Result("good", f"The models in {at.name} have their animations, their camera and a material for every part.")


def _parts(a: About) -> list[dict[str, Any]]:
    return [p for e in a.project.get("edits") or [] if e.get("on", True) and e["type"] == "model" for p in e.get("parts") or []]


@_check
def swings(a: About) -> Result:
    """Cloth has to be asked for, part by part."""
    on = [p.get("name") or "a part" for p in _parts(a) if p.get("swing")]
    if on:
        return Result("good", f"These parts swing: {in_words(on, 6)}.", "Is it another part of your own model that stays stiff? Click it on the Body and clothes page and tick \"This part swings\".", "page:models")
    if not any(e["type"] == "model" for e in a.project.get("edits") or []):
        return Result("skip", "This mod changes no model.")
    return Result("bad", "No part of this mod is set to swing.", "This is for models of your own. On the Body and clothes page click the part that has your model on it and tick \"This part swings\". \"Show it walking\" plays it right there.", "page:models")


@_check
def title(a: About) -> Result:
    """DMM sorts a mod by the hero in its title."""
    if not a.project.get("name"):
        return Result("skip", "There is no title to look at yet.")
    heroes = dmm.heroes_of(a.game, a.project)
    points = [p for p in dmm._title(a.project["name"], a.game, heroes) if p.state != "ok"]
    if not points and not heroes:
        return Result("skip", "This mod changes no hero, and its title names none.")
    if points:
        return Result("bad" if points[0].state == "fix" else "note", points[0].text, points[0].fix, "name")
    return Result("good", "The title names one hero, spelled as in the game.")
