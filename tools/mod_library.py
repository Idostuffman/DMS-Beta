"""All mods in Deadlock's addons folder: what they change, which are on, who wins when two change the same file, and what an update did to them."""

from __future__ import annotations

import json
import os
import re
import struct
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import modkit
from modkit import ModError

if TYPE_CHECKING:
    from modkit import Game

ON = re.compile(r"pak(\d\d)_dir\.vpk", re.I)
OFF = re.compile(r"(?:(.+?)_)?pak(\d\d)(?:-(.+))?_dir\.vpk", re.I)
MINE = "off"
KINDS = (("map", re.compile(r"^maps/")), ("menus", re.compile(r"^panorama/(?!images/)|^resource/")), ("pictures", re.compile(r"^panorama/images/")), ("effects", re.compile(r"^particles/")),
         ("sounds", re.compile(r"\.vsnd(evts|stck)?_c$")), ("animations", re.compile(r"\.v(nmclip|nmgraph[^/]*|nmskel|anim|agrp|seq)_c$")), ("models", re.compile(r"\.(vmdl|vmesh|vphys|vmorf)_c$")),
         ("skins", re.compile(r"\.(vmat|vtex)_c$")), ("game rules", re.compile(r"^scripts/")))


@dataclass
class Mod:
    file: Path
    number: int
    on: bool
    name: str
    manager: str = ""
    ours: dict[str, Any] | None = None
    size: int = 0
    files: dict[str, int] = field(default_factory=dict)
    heroes: list[str] = field(default_factory=list)
    kinds: list[str] = field(default_factory=list)
    gone: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    broken: str = ""

    @property
    def key(self) -> str:
        return self.file.name

    @property
    def mine(self) -> bool:
        """Its project is on this computer. Others share mods made with the studio too."""
        return bool(self.ours and self.ours.get("mine"))


@dataclass
class Clash:
    winner: Mod
    loser: Mod
    files: list[str]


def checksums(vpk: Path) -> dict[str, int]:
    """path -> checksum of everything in a VPK."""
    out: dict[str, int] = {}
    with vpk.open("rb") as f:
        head = f.read(12)
        if len(head) < 12:
            raise ModError(f"{vpk.name} is empty.")
        sig, ver, size = struct.unpack("<III", head)
        if sig != 0x55AA1234:
            raise ModError(f"{vpk.name} is not a mod VPK.")
        if ver == 2:
            f.read(16)
        d = f.read(size)
    if len(d) < size:
        raise ModError(f"{vpk.name} is cut off, probably by an interrupted download.")
    at = 0

    def word() -> str:
        nonlocal at
        end = d.index(0, at)
        s, at = d[at:end].decode("utf-8", "replace"), end + 1
        return s

    while ext := word():
        while folder := word():
            while name := word():
                crc, pre = struct.unpack_from("<IH", d, at)
                at += 18 + pre
                out[("" if folder == " " else folder + "/") + name + ("" if ext == " " else "." + ext)] = crc
    return out


def folder(game: Game) -> Path:
    return game.dir / "addons"


def _manager_list(game: Game) -> dict[str, Any]:
    try:
        d = json.loads((folder(game) / ".dmm.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and isinstance(d.get("mods"), dict) else {}
    except (OSError, ValueError):
        return {}


def _manager_names() -> dict[str, str]:
    """What Deadlock Mod Manager calls its mods."""
    try:
        d = json.loads((Path(os.environ.get("APPDATA", "")) / "dev.stormix.deadlock-mod-manager" / "state.json").read_text(encoding="utf-8"))["local-config"]
        d = json.loads(d) if isinstance(d, str) else d
        return {str(m["remoteId"]): str(m["name"]) for m in d["state"]["localMods"] if m.get("remoteId") and m.get("name")}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def _notes_file() -> Path:
    return modkit.IMPORTS / "mod_library.json"


def _notes() -> dict[str, Any]:
    try:
        d = json.loads(_notes_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _codes(game: Game) -> dict[str, str]:
    """Words in file paths that stand for a hero -> the hero's id."""
    out: dict[str, str] = {}
    for h in game.heroes():
        for w in (h["id"].removeprefix("hero_"), h["folder"].split("/")[2], Path(h["model"]).name.split(".")[0], *(Path(p).name.split("_card")[0] for p in h["images"] if "_card" in p)):
            out.setdefault(w.lower(), h["id"])
    return out


def _whom(path: str, codes: dict[str, str]) -> str:
    parts = path.lower().split("/")
    for p in parts[1:-1]:
        if p in codes:
            return codes[p]
    words = parts[-1].split(".")[0].split("_") if len(parts) > 2 and ("heroes" in parts or "hud" in parts or parts[0] in ("sounds", "particles")) else []
    return next((codes[w] for i in range(len(words), 0, -1) if (w := "_".join(words[:i])) in codes), "")


def scan(game: Game) -> list[Mod]:
    """Every mod, those that are on first and in the order the game reads them. Only reads."""
    import dmm
    here = dmm.installed()
    listed, names, codes = _manager_list(game).get("mods") or {} if here else {}, _manager_names() if here else {}, _codes(game)
    owner = {v: k for k, m in listed.items() if isinstance(m, dict) for v in [*(m.get("currentVpks") or []), *(m.get("disabledVpks") or [])]}
    ours = {i["file"]: i for i in modkit.installed_info(game)}
    notes, version, fresh, known = _notes(), game.version(), False, modkit.project_files()
    out = []
    for p in sorted(folder(game).glob("*_dir.vpk")) if folder(game).is_dir() else []:
        on, off = ON.fullmatch(p.name), OFF.fullmatch(p.name)
        m = Mod(p, int(on[1]) if on else int(off[2]) if off else 0, bool(on), "", owner.get(p.name, ""), ours.get(p.name))
        m.size = sum(x.stat().st_size for x in parts(p))
        try:
            m.files = checksums(p)
        except (ModError, OSError, ValueError, struct.error) as exc:
            m.broken = str(exc) if isinstance(exc, ModError) else f"{p.name} can't be read."
        if modkit.TRIAL in m.files:
            continue
        if m.ours is None and modkit.MARKER in m.files:
            m.ours = _own_note(p, known)
        real = [f for f in m.files if f != modkit.MARKER]
        who = Counter(w for f in real if (w := _whom(f, codes)))
        m.heroes = [h for h, n in who.most_common() if n >= max(1, who.most_common(1)[0][1] * .1)]
        kinds = Counter(next((k for k, r in KINDS if r.search(f)), "other files") for f in real)
        m.kinds = [k for k, _n in kinds.most_common()]
        mark = _mark(m.size, m.files)
        m.name = (m.ours or {}).get("name") or names.get(m.manager) or _title(p.name) or str((notes.get("names") or {}).get(mark) or "") or str((notes.get(mark) or {}).get("name") or "") or _guess(game, m)
        m.gone = [f for f in real if f not in game.files and _was_the_games(f)] if not m.mine else []
        if real and not m.broken:
            old = notes.get(mark)
            if not old or old.get("version") != version:
                now = {f: _vanilla(game).get(f, 0) for f in real if f in game.files}
                if not old:
                    notes[mark], fresh = {"version": version, "game": now, "name": m.name}, True
                else:
                    m.changed = [f for f, c in old["game"].items() if now.get(f, 0) != c]
        out.append(m)
    if fresh:
        try:
            modkit.save_bytes(_notes_file(), json.dumps(notes).encode())
        except OSError:
            pass
    return sorted(out, key=lambda m: (not m.on, m.number if m.on else 0, m.name.lower()))


_VANILLA: dict[str, dict[str, int]] = {}


def _vanilla(game: Game) -> dict[str, int]:
    k = f"{game.pak}{game.version()}"
    if k not in _VANILLA:
        _VANILLA.clear()
        _VANILLA[k] = checksums(game.pak)
    return _VANILLA[k]


def _mark(size: int, files: dict[str, int]) -> str:
    """Stands for a mod whatever its file is called."""
    return f"{size}:{sum(files.values()) & 0xffffffff:x}"


def _own_note(p: Path, known: dict[str, list[Path]]) -> dict[str, Any]:
    """For one that is switched off."""
    d = modkit.mod_note(p) or {}
    return {"name": str(d.get("name") or ""), "project": str(d.get("project") or ""), "author": str(d.get("author") or ""), "version_of": str(d.get("version_of") or ""), "old": False, "mine": modkit.made_by_me(d, known)}


def _title(file: str) -> str:
    """pak51-yamato-remodel-color-3-red_dir.vpk -> Yamato remodel color 3 red; "" when the name says nothing."""
    m = OFF.fullmatch(file)
    words = m[3] if m else re.sub(r"_dir\.vpk$", "", file)
    s = re.sub(r"-[0-9a-f]{5}$", "", words or "")
    s = re.sub(r"[-_]+", " ", s).strip()
    return s[:1].upper() + s[1:]


def _guess(game: Game, m: Mod) -> str:
    """A name for a mod that has none: what it changes."""
    who = [game.hero(h)["name"] for h in m.heroes[:2]]
    return " and ".join(who) + (" " if who else "") + " and ".join(m.kinds[:2]) if m.kinds else m.file.name


def _was_the_games(f: str) -> bool:
    """Files that only make sense as a replacement: nothing but the game itself would ask for them."""
    return f.startswith(("panorama/images/heroes/", "scripts/", "soundevents/")) or bool(re.match(r"models/heroes_\w+/[^/]+/[^/]+\.vmdl_c$", f))


parts = modkit.mod_parts


def clashes(mods: list[Mod]) -> list[Clash]:
    """(the mod whose files are shown, one that brings other versions of them, those files), over all mods that are on."""
    shown: dict[str, Mod] = {}
    out: dict[tuple[str, str], Clash] = {}
    for m in sorted((m for m in mods if m.on and not m.broken), key=lambda m: m.number):
        for f, c in m.files.items():
            if f == modkit.MARKER:
                continue
            first = shown.setdefault(f, m)
            if first is not m and first.files[f] != c:
                out.setdefault((first.key, m.key), Clash(first, m, [])).files.append(f)
    for x in out.values():
        x.files.sort()
    order = {m.key: i for i, m in enumerate(sorted(mods, key=lambda m: m.number))}
    return sorted(out.values(), key=lambda x: (order[x.winner.key], order[x.loser.key]))


def in_words(files: list[str], game: Game) -> str:
    """"the skins and sounds of Haze": what a list of game files is about."""
    codes = _codes(game)
    kinds = [k for k, _n in Counter(next((k for k, r in KINDS if r.search(f)), "other files") for f in files).most_common(3)]
    who = [game.hero(h)["name"] for h, _n in Counter(filter(None, (_whom(f, codes) for f in files))).most_common(3)]
    listed = lambda x: " and ".join([", ".join(x[:-1]), x[-1]] if len(x) > 1 else x)  # noqa: E731
    return listed(kinds) + (f" of {listed(who)}" if who else "")


def ready() -> None:
    """Before a change."""
    import dmm
    dmm.hands_off()
    if modkit.deadlock_running():
        raise ModError("Deadlock is running and keeps its mod files open. Close it first.")


def _rename(game: Game, moves: list[tuple[Path, str]]) -> None:
    """Give these mods (with their other pieces) new names, all or none."""
    steps: list[tuple[Path, Path]] = []
    for p, new in moves:
        old_stem, new_stem = p.name[:-len("_dir.vpk")], new[:-len("_dir.vpk")]
        steps += [(x, x.with_name(new_stem + x.name[len(old_stem):])) for x in parts(p)]
    leaving = {a for a, _b in steps}
    for _a, b in steps:
        if b.exists() and b not in leaving:
            raise ModError(f"There is a file called {b.name} already, so nothing was changed.")
    done: list[tuple[Path, Path]] = []
    try:
        for a, _b in steps:
            a.rename(t := a.with_name(a.name + ".moving"))
            done.append((a, t))
        for a, b in steps:
            t = a.with_name(a.name + ".moving")
            t.rename(b)
            done.remove((a, t))
            done.append((a, b))
    except OSError as exc:
        for a, now in done:
            now.rename(a.with_name(a.name + ".back"))
        for a, _now in done:
            a.with_name(a.name + ".back").rename(a)
        raise ModError(f"The mod could not be changed. Is its file open in another program?\n({exc})") from None


def free_number(game: Game, want: int = 0) -> int:
    used = {int(m[1]) for p in folder(game).glob("*.vpk") if (m := re.match(r"pak(\d\d)_", p.name, re.I))}
    if want and want not in used:
        return want
    n = next((n for n in range(1, 100) if n not in used), 0)
    if not n:
        raise ModError("All 99 places for mods are taken. Turn one off first.")
    return n


def switch(game: Game, m: Mod, on: bool) -> str:
    """Turn a mod on or off; returns the new file name."""
    if m.on == on:
        return m.key
    ready()
    if on:
        new = f"pak{free_number(game, m.number):02d}_dir.vpk"
    else:
        new = f"{m.manager or MINE}_{m.key}"
        n = 2
        while (folder(game) / new).exists():
            new, n = f"{m.manager or MINE}{n}_{m.key}", n + 1
    _rename(game, [(m.file, new)])
    return new


def let_win(game: Game, winner: Mod, loser: Mod, mods: list[Mod] | None = None) -> None:
    """The game reads `winner` before `loser` and every other mod in `mods` that brings the same files. The order of the others stays."""
    on = sorted((m for m in mods or [winner, loser] if m.on), key=lambda m: m.number)
    rivals = [m for m in on if m.number < winner.number and (m.key == loser.key or any(f != modkit.MARKER and winner.files.get(f, c) != c for f, c in m.files.items()))]
    if not rivals:
        return
    first = rivals[0].number
    used = {int(x[1]) for p in folder(game).glob("*.vpk") if (x := re.match(r"pak(\d\d)_", p.name, re.I))}
    if free := next((n for n in range(first - 1, 0, -1) if n not in used), 0):
        ready()
        _rename(game, [(winner.file, f"pak{free:02d}_dir.vpk")])
        return
    row = [m for m in on if first <= m.number < winner.number]
    ready()
    _rename(game, [(winner.file, row[0].key), *((m.file, to.key) for m, to in zip(row, [*row[1:], winner]))])


def add(game: Game, vpk: Path) -> str:
    """Put a downloaded mod into the game as it is."""
    ready()
    if vpk.parent.resolve() == folder(game).resolve():
        raise ModError(f"{vpk.name} is in Deadlock's mod folder already.")
    if not re.search(r"_dir\.vpk$", vpk.name, re.I) and re.search(r"_\d{3}\.vpk$", vpk.name):
        raise ModError(f"{vpk.name} is only one piece of a mod. Pick the file whose name ends in _dir.vpk.")
    files = checksums(vpk)
    modkit.check_whole(vpk)
    pieces = parts(vpk) if vpk.name.lower().endswith("_dir.vpk") else [vpk]
    stem = f"pak{free_number(game):02d}"
    folder(game).mkdir(parents=True, exist_ok=True)
    made: list[Path] = []
    try:
        for x in reversed(pieces):
            to = folder(game) / (f"{stem}_dir.vpk" if x is vpk or x == vpk else stem + x.name[-8:])
            tmp = to.with_name(to.name + ".moving")
            made += [tmp, to]
            modkit.shutil.copy2(x, tmp)
            tmp.rename(to)
    except OSError as exc:
        for x in made:
            x.unlink(missing_ok=True)
        raise ModError(f"The mod could not be copied into the game. Is the disk full?\n({exc})") from None
    if not re.fullmatch(r"pak\d+(_dir)?", vpk.stem, re.I):
        notes = _notes()
        name = re.sub(r"_dir$", "", vpk.stem, flags=re.I).replace("_", " ").strip()
        notes["names"] = {**(notes.get("names") or {}), _mark(sum(x.stat().st_size for x in pieces), files): name}
        try:
            modkit.save_bytes(_notes_file(), json.dumps(notes).encode())
        except OSError:
            pass
    return f"{stem}_dir.vpk"
