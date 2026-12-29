"""Everything that concerns Deadlock Mod Manager (DMM), and nothing of it is anywhere else: whether it is here, files it takes, the check before"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unicodedata
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any

import modkit
from modkit import ModError

if TYPE_CHECKING:
    from modkit import Game

NAME = "Deadlock Mod Manager"
EXE = "deadlock-mod-manager.exe"
MANIFEST = "mod-interchange.json"
FORMAT, VERSION = "deadlock-mod-interchange", 1
ADD = "Mods Library > Add Local Mod"
IMPORT = "Import from other mod managers"
RISK = "Valve has published no rules for mods in Deadlock, so using them is at your own risk."
BUILT = re.compile(r"\.(v[a-z]+_c)$", re.I)
ALSO = re.compile(r"\.(txt|cfg|webm|res|json)$", re.I)


def installed() -> Path | None:
    """DMM's program, or None."""
    if sys.platform != "win32":
        return None
    import winreg
    places = []
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{NAME}") as k:
                places.append(Path(str(winreg.QueryValueEx(k, "InstallLocation")[0]).strip('" ')))
        except OSError:
            pass
    places.append(Path(os.environ.get("LOCALAPPDATA", "")) / NAME)
    return next((p / EXE for p in places if p.is_absolute() and (p / EXE).is_file()), None)


def hands_off() -> None:
    """Before anything is changed in the addons folder."""
    if installed():
        raise ModError(f"{NAME} looks after the mods in Deadlock, so the studio leaves them alone.\nAdd, turn on or off, sort and delete them there.")


def button() -> str:
    """What the studio's main button is called."""
    return "Build for Mod Manager" if installed() else "Put it in my game"


def next_step() -> str:
    return f"{button()} makes the file for {NAME}." if installed() else f"{button()} puts it into Deadlock."


def vpk_name(title: str) -> str:
    """"Haze: Red Coat" -> haze_red_coat_dir.vpk. Without the version, as DMM replaces a mod's files by name."""
    s = unicodedata.normalize("NFKD", title.replace("ß", "ss")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")[:60].strip("_")
    s = re.sub(r"_dir$", "", s)
    if not s:
        s = f"mod_{zlib.crc32(title.encode()):08x}" if title.strip() else "mod"
    return f"{'mod_' if re.fullmatch(r'pak[0-9]+', s) else ''}{s}_dir.vpk"


def vpk_names(titles: list[str]) -> list[str]:
    """The same for all versions of a mod, no name twice."""
    out: list[str] = []
    for t in titles:
        name, n = vpk_name(t), 2
        while name in out:
            name, n = f"{vpk_name(t)[:-len('_dir.vpk')]}_{n}_dir.vpk", n + 1
        out.append(name)
    return out


def named_heroes(title: str, names: list[str]) -> list[str]:
    """Heroes in a title, as words of their own, in any spelling."""
    out, rest = [], title
    for n in sorted(names, key=len, reverse=True):
        rest, hits = re.subn(rf"(?<!\w){re.escape(n)}(?!\w)", " ", rest, flags=re.I)
        if hits:
            out.append(n)
    return sorted(out, key=lambda n: title.lower().index(n.lower()))


def heroes_of(game: Game, project: dict[str, Any]) -> list[str]:
    """The names of those whom a project changes."""
    out = []
    for e in (e for v in modkit.versions(project) for e in v["edits"] if e.get("on", True) and e.get("hero")):
        try:
            h = game.main_form(game.hero(e["hero"]))
        except ModError:
            continue
        if h["id"].startswith("hero_"):
            out.append(h["name"])
    return list(dict.fromkeys(out))


KINDS = {"material": "Skins", "model": "Skins", "animation": "Animations", "sound": "Sounds", "soundevent": "Sounds", "image": "Pictures and icons", "effect": "Effects", "hud": "HUD", "world": "Maps"}


def category(project: dict[str, Any]) -> str:
    """What most of a mod is about. DMM and the mod sites have lists of their own; this is the word to look for there."""
    n: dict[str, int] = {}
    for e in (e for v in modkit.versions(project) for e in v["edits"] if e.get("on", True)):
        if k := KINDS.get(e["type"]):
            n[k] = n.get(k, 0) + 1
    return max(n, key=lambda k: n[k]) if n else "Animations" if project.get("include_taunts") else "Other"


def write_zip(out: Path, mods: list[tuple[Path, str]]) -> Path:
    """`mods`: (a mod file, the name it gets). All numbered pieces of one come along. An older zip stays whole until the new one is."""
    if len({n.lower() for _p, n in mods}) != len(mods):
        raise ModError("Two mod files in this zip would have the same name. Give the versions of your mod different names.")
    tmp = out.with_name(out.name + ".tmp")
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for vpk, name in mods:
                for p in modkit.mod_parts(vpk):
                    z.write(p, name if p == vpk else name[:-len("_dir.vpk")] + p.name[-len("_000.vpk"):])
        os.replace(tmp, out)
    except OSError as exc:
        raise ModError(f"{out.name} could not be written into {out.parent}. Is the disk full, or is the file open in another program?\n({exc})") from None
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
    return out


@dataclass
class Point:
    state: str
    text: str
    fix: str = ""
    files: list[str] = field(default_factory=list)


def _some(names: list[str], n: int = 3) -> str:
    return ", ".join(names[:n]) + (f" and {len(names) - n} more" if len(names) > n else "")


def _whole(vpk: Path) -> dict[str, int]:
    """The checksums of all files in a mod, after reading every one of them."""
    import mod_library
    listed = mod_library.checksums(vpk)
    bad = [f for f, data in modkit.read_vpk(vpk).items() if zlib.crc32(data) != listed.get(f)]
    if bad:
        raise ModError(f"{vpk.name} is damaged: {_some(bad)}.")
    return listed


def check(archive: Path, game: Game | None = None, title: str = "", heroes: list[str] | None = None) -> list[Point]:
    """`heroes`: the names of those whom the mod changes. Without `game` nothing is compared with Deadlock's files."""
    out: list[Point] = []
    again = "Build it again. If it stays like this, the disk may be full or damaged."
    with tempfile.TemporaryDirectory(prefix="dms_dmm_") as d:
        top, names = Path(d), []
        try:
            with zipfile.ZipFile(archive) as z:
                infos = [i for i in z.infolist() if not i.is_dir()]
                names = [i.filename for i in infos]
                flat = [PurePosixPath(n.replace("\\", "/")).name for n in names]
                twice = sorted({n for n in flat if [x.lower() for x in flat].count(n.lower()) > 1})
                for i, n in zip(infos, flat):
                    if n.lower().endswith(".vpk") and n not in twice:
                        with z.open(i) as a, (top / n).open("wb") as b:
                            shutil.copyfileobj(a, b, 1 << 20)
        except (OSError, zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, NotImplementedError) as exc:
            return [Point("fix", f"{archive.name} can't be opened ({exc}).", again)]
        vpks = [n for n in flat if n.lower().endswith(".vpk")]
        pieces = [n for n in vpks if re.search(r"_\d{3}\.vpk$", n, re.I)]
        heads = [n for n in vpks if n not in pieces]
        if twice:
            out.append(Point("fix", f"Two files have the same name: {_some(twice)}.", "Give the versions of your mod different names, then build it again.", twice))
        if wrong := [n for n in heads if not n.endswith("_dir.vpk")]:
            out.append(Point("fix", f"The name must end in _dir.vpk: {_some(wrong)}.", "Rename the file, or build it again here.", wrong))
        if lost := [n for n in pieces if n[:-len("_000.vpk")].lower() + "_dir.vpk" not in [h.lower() for h in heads]]:
            out.append(Point("fix", f"These pieces have no _dir.vpk that belongs to them: {_some(lost)}.", "Put all files of that mod into the zip.", lost))
        if not heads:
            out.append(Point("fix", "There is no mod file in the zip.", again))
        files: dict[str, dict[str, int]] = {}
        models: list[Point] = []
        for n in dict.fromkeys(h for h in heads if h not in twice):
            try:
                files[n] = _whole(top / n)
            except (ModError, OSError, ValueError, IndexError) as exc:
                out.append(Point("fix", str(exc) if isinstance(exc, ModError) else f"{n} can't be read.", again, [n]))
        if game and files:
            models = _models(game, [top / n for n in files])
    if not out:
        out.append(Point("ok", f"The zip opens, and {'its mod file is' if len(files) == 1 else 'both mod files are' if len(files) == 2 else f'all {len(files)} mod files are'} complete and well named."))
    inside = {f: c for got in files.values() for f, c in got.items() if f != modkit.MARKER}
    odd = sorted(f for f in inside if not BUILT.search(f) and not ALSO.search(f))
    beside = [n for n in names if not n.lower().endswith((".vpk", "readme.txt"))]
    if odd or beside:
        out.append(Point("fix", f"There are files in it that the game can't use, such as sources or backups: {_some(beside + odd)}.",
                         "Take them out. If they come from a mod that you merged, untick that mod in the list \"Changes in this mod\" and build again.", beside + odd))
    elif files:
        out.append(Point("ok", "No source files or backups are in it."))
    if game and inside:
        out += _against_game(game, files) + models
    out += _title(title, game, heroes)
    return out


def _models(game: Game, vpks: list[Path]) -> list[Point]:
    """Links to the animations, camera points and materials of the models in it."""
    import model_check
    out: list[Point] = []
    for v in vpks:
        files = modkit.read_vpk(v)
        if any(f.endswith(".vmdl_c") for f in files):
            for found in model_check.check(game, files).values():
                out += [p for f in found if (p := Point(f.state, f.text, f.fix or ("Build it again. If it comes from a merged mod, look for a newer version of that mod." if f.state == "fix" else ""), f.files)) not in out]
    return out


def _against_game(game: Game, files: dict[str, dict[str, int]]) -> list[Point]:
    import mod_library
    out, vanilla = [], mod_library._vanilla(game)
    same = sorted({f for got in files.values() for f, c in got.items() if vanilla.get(f) == c})
    in_game = lambda f: f in game.files or (game.dir / f).is_file()  # noqa: E731
    own = sorted({f for got in files.values() for f in got if f != modkit.MARKER and not in_game(f)})
    gone = [f for f in own if mod_library._was_the_games(f)]
    if none := [n for n, got in files.items() if not any(in_game(f) for f in got)]:
        out.append(Point("fix", f"{_some(none)} replaces nothing in Deadlock, so nothing would change in the game.", "Deadlock may have renamed the files. Press Repair in the main window, then build again.", none))
    else:
        out.append(Point("ok", "The mod replaces files that this version of Deadlock has."))
    if gone:
        out.append(Point("fix", f"Deadlock has no file of this name any more: {_some(gone)}.", "Press Repair in the main window, then build again.", gone))
    if new := [f for f in own if f not in gone]:
        out.append(Point("note", f"{len(new)} file{'s' * (len(new) > 1)} in it replace{'s' * (len(new) == 1)} nothing. That is normal for new textures, sounds and models that the replaced files use.", "", new))
    if same:
        out.append(Point("note", f"{len(same)} file{'s are' if len(same) > 1 else ' is'} the same as in Deadlock now: {_some([f.split('/')[-1] for f in same])}.",
                         "They would hide what an update changes there. If they come from a merged mod, look for a smaller version of it. After an update, build your mod again.", same))
    return out


def _title(title: str, game: Game | None, heroes: list[str] | None) -> list[Point]:
    if not title or not game or heroes is None:
        return []
    there = named_heroes(title, [h["name"] for h in game.heroes()])
    if not heroes:
        return [Point("note", f"The title names {modkit.in_words(there)}, but the mod changes no hero.", "DMM would sort it under that hero. Leave the name out if that is wrong.")] if there else []
    if len(there) > 1:
        return [Point("fix", f"The title names {len(there)} heroes: {modkit.in_words(there)}.", "Leave only one in it. DMM sorts the mod by that name.")]
    if not there:
        return [Point("fix", "The title names no hero, so DMM may not know whom the mod is for.", f"Call it, for example, \"{heroes[0]} {title}\".")]
    if there[0] not in heroes:
        return [Point("fix", f"The title names {there[0]}, but the mod changes {modkit.in_words(heroes)}.", f"Put {heroes[0]} into the title instead.")]
    if not re.search(rf"(?<!\w){re.escape(there[0])}(?!\w)", title):
        return [Point("fix", f"The hero is written differently in the game: {there[0]}.", f"Write {there[0]} in the title.")]
    out = [Point("ok", f"The title names one hero, {there[0]}.")]
    if len(heroes) > 1:
        out.append(Point("note", f"The mod changes {modkit.in_words(heroes)}, but DMM sorts it only under {there[0]}."))
    return out


def ready(points: list[Point]) -> bool:
    return not any(p.state == "fix" for p in points)


def _hash(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while part := f.read(1 << 20):
            h.update(part)
    return h.hexdigest()


def write_folder(out: Path, mods: list[dict[str, Any]]) -> Path:
    """A folder that DMM and other managers read. `mods`: name, vpks [(file, name)] of which the first one is chosen, and optionally author, description, category, hero."""
    if out.exists() and any(out.iterdir()):
        raise ModError(f"The folder {out} is not empty. Pick another one.")
    listed: list[dict[str, Any]] = []
    try:
        for i, m in enumerate(mods):
            slug = vpk_name(m["name"])[:-len("_dir.vpk")]
            files = []
            for vpk, name in m["vpks"]:
                if len(modkit.mod_parts(vpk)) > 1:
                    raise ModError(f"{vpk.name} is in several pieces, which can't go into such a folder. Export it as a zip.")
                rel = PurePosixPath("files", f"{i:03d}-{slug}", name)
                (to := out / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(vpk, to)
                files.append({"name": name, "path": str(rel), "sha256": _hash(to), "size": to.stat().st_size, "selected": not files})
            local = f"sha256:{files[0]['sha256']}"
            listed.append({"key": f"local:{local}", "name": m["name"], "enabled": True, "order": i, "origin": {"provider": "local", "localId": local}, "files": files,
                           **{k: m[k] for k in ("author", "description", "category", "hero") if m.get(k)}})
        doc = {"format": FORMAT, "version": VERSION, "createdAt": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime()), "source": {"manager": "deadlock-modding-studio"},
               "contents": ["mods"], "mods": listed, "warnings": []}
        modkit.save_bytes(out / MANIFEST, json.dumps(doc, indent=2, ensure_ascii=False).encode())
    except OSError as exc:
        raise ModError(f"The folder {out} could not be written. Is the disk full?\n({exc})") from None
    if wrong := check_folder(out):
        raise ModError("The folder is not right:\n" + "\n".join(wrong))
    return out


def check_folder(folder: Path) -> list[str]:
    """What an importer would reject or skip, by the format's description."""
    try:
        d = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f"{MANIFEST} can't be read ({exc})."]
    if not isinstance(d, dict) or d.get("format") != FORMAT or d.get("version") != VERSION:
        return [f"{MANIFEST} is of another kind or version."]
    if not isinstance(d.get("mods"), list):
        return [f"{MANIFEST} lists no mods."]
    out, keys, paths = [], set(), set()
    for m in d["mods"]:
        who = m.get("name") or "A mod without a name"
        if not m.get("name") or not isinstance(m.get("enabled"), bool) or not isinstance(m.get("order"), int) or (m.get("origin") or {}).get("provider") not in ("local", "gamebanana") or not m.get("files"):
            out.append(f"{who}: something is missing in its entry.")
        if not re.fullmatch(r"local:.+|gamebanana:(mod|sound):\d+", str(m.get("key"))) or m["key"] in keys:
            out.append(f"{who}: its key is wrong or there twice.")
        keys.add(m.get("key"))
        for f in m.get("files") or []:
            rel = str(f.get("path") or "")
            if not rel or "\\" in rel or ":" in rel or rel.startswith("/") or ".." in rel.split("/") or rel.lower() in paths:
                out.append(f"{who}: the path {rel} is not allowed.")
                continue
            paths.add(rel.lower())
            p = folder / rel
            if not p.is_file():
                out.append(f"{who}: {rel} is missing.")
            elif f.get("size") != p.stat().st_size or f.get("sha256") != _hash(p):
                out.append(f"{who}: {rel} is not the file that is listed.")
    return out
