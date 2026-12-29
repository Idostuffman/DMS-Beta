"""Every sound of the game under a readable name."""

from __future__ import annotations

import codecs
import re
import zlib
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

VERSION = 7
codecs.register_error("old_windows", lambda e: (e.object[e.start:e.end].decode("cp1252", "replace"), e.end))
STEP = re.compile(r"footstep|jump_?land", re.I)
STEP_FILE = re.compile(r"footstep|jump_land", re.I)
FOOTSTEP_TEXT = "Footsteps can't be changed. Everyone in a match has to hear them the way the game made them."

AREAS = [("items", "Items"), ("everyone", "Everyone: moving, fighting, souls"), ("npcs", "Troopers, bosses and jungle"), ("announcer", "Announcer, shopkeeper, guides"),
         ("music", "Music"), ("menus", "Menus and shop"), ("world", "Map and surroundings"), ("others", "Heroes that aren't playable yet"), ("files", "Files the game doesn't list")]
SCRIPT_NAMES = {"neut_camps": "Jungle camps", "neut_bugs": "Bugs", "neut_gargoyle": "Gargoyle", "neut_vaults": "Vaults", "troopers": "Troopers", "guardians": "Guardians", "walkers": "Walkers",
                "titan": "Patron", "shrines": "Shrines", "watchers": "Watchers", "music_arpeggiator": "Hideout bell", "_shared": "Shared by heroes", "ui": "Menus", "ui_temp": "Menus, more",
                "chat_wheel": "Chat wheel", "cosmetics": "Cosmetics", "gameplay": "Souls, pickups and Hideout", "player": "Moving, melee and healing", "damage": "Taking and dealing damage",
                "powerups": "Powerups", "status_effects": "Status effects", "ziplines": "Ziplines", "utility": "Utility", "world": "Map objects", "breakables": "Breakables",
                "world_ambient_emitters": "Ambient objects", "ambience_hideout": "Hideout", "lane_outdoor": "Lanes, outside", "new_player_vo": "Tutorial", "weapons_shared": "Shared gun sounds",
                "citadel_base_events": "Building blocks", "citadel_volume_falloff": "Building blocks", "dialog_base_events": "Building blocks", "armor": "Vitality items", "tech": "Spirit items", "weapon": "Weapon items",
                "generated_vo_misc": "Voices", "hero_vote_reveal": "Hero vote", "mid": "Mid boss area", "teambase": "Team base", "interiors": "Interiors", "lanes": "Lanes", "soundevents_voip": "Voice chat"}
SPEAKERS = {"announcer": "Announcer (the patrons)", "book": "The book", "shopkeeper": "Shopkeeper", "idol": "Soul Urn", "newscaster": "Newscaster", "gremlin": "Gremlins", "tutorial": "Tutorial", "unlock": "Unlocks"}
VO_GROUPS = [(r"ping", "Voice: pings and chat wheel"), (r"pain|effort|death|dash_effort|\w+_(pain|effort|death)", "Voice: grunts, pain and death"), (r"kill_|killstreak|melee_kill|end_streak|revenge", "Voice: kills"),
             (r"match", "Voice: talk before the match"), (r"use|desperation|power|ult", "Voice: uses an ability"), (r"upgrade", "Voice: upgrades an ability"), (r"ally|allies", "Voice: about allies"),
             (r"enemy", "Voice: about enemies"), (r"select|unselect|vote|win|lose|portrait", "Voice: hero select and results")]
LAYERS = {"vsnd_files_tail": "Echo", "vsnd_files_tail_interior": "Echo indoors", "vsnd_files_last_shot": "Last bullet", "vsnd_files_low_ammo": "Almost empty", "vsnd_files_close": "Close by",
          "vsnd_files_mid": "Some way off", "vsnd_files_far": "Far away", "vsnd_files_fx": "Effect layer", "vsnd_files_rooftop_layer": "Rooftops", "vsnd_files_main_exterior": "Outdoors"}
OVERLAY = re.compile(r"tail|last_shot|low_ammo|_close$|_mid$|_far$|_fx$|rooftop|track_\d")
GENERIC = re.compile(r"^(cast\w*|select\w*|deselect|mod|modifier|proj\w*|debuff|buff\w*|hit|impact\w*|channel|loop|start|stop|end|expire\w*|victim|target|self|enemy|ally|local\w*|delay|charge\w*|explo\w*|fire)$", re.I)
WORDS = {"wpn": "gun", "lp": "loop", "proj": "projectile", "vo": "voice", "npc": "NPC", "ui": "menu", "amb": "ambience", "oneshot": "one-shot", "progession": "results", "mod": "effect",
         "koth": "KOTH", "ap": "AP", "hud": "HUD", "xmas": "Christmas", "nye": "New Year"}


@dataclass(slots=True)
class Row:
    """One sound the player can change: a layer of an event, or (`event` empty) a single file."""
    key: str
    name: str
    group: str
    area: str
    files: tuple[str, ...]
    event: str = ""
    text: str = ""
    locked: bool = False
    inherited: bool = False
    shared: tuple[str, ...] = ()
    find: str = ""
    seconds: float = 0
    heirs: tuple[str, ...] = ()

    @property
    def script(self) -> str:
        return self.key.split("#")[0] if self.event else ""

    @property
    def slot(self) -> str:
        return self.key.split("#")[2] if self.event else ""


@dataclass
class Catalog:
    rows: list[Row] = field(default_factory=list)
    locked: frozenset[str] = frozenset()
    locked_events: frozenset[str] = frozenset()
    guarded: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        self.index = {r.key: r for r in self.rows}
        self.by_area: dict[str, list[Row]] = defaultdict(list)
        self.of_file: dict[str, list[Row]] = defaultdict(list)
        self.by_event: dict[str, list[Row]] = defaultdict(list)
        for r in self.rows:
            self.by_area[r.area].append(r)
            if r.event:
                self.by_event[r.event].append(r)
            for f in r.files:
                self.of_file[f].append(r)

    def __reduce__(self) -> Any:
        return Catalog, (self.rows, self.locked, self.locked_events, self.guarded)

    def layers(self, row: Row) -> list[Row]:
        """All layers of the row's event, the main one first."""
        return self.by_event[row.event] if row.event else [row]

    def search(self, words: str, area: str = "") -> list[Row]:
        parts = words.lower().split()
        return [r for r in (self.by_area.get(area, []) if area else self.rows) if all(p in r.find for p in parts)]

    def is_step(self, rel: str) -> bool:
        return rel in self.locked or rel.startswith(("sounds/", "soundstacks/")) and bool(STEP_FILE.search(rel))


def events(text: str) -> dict[str, tuple[int, int]]:
    """Name -> start and end of the event's body."""
    out = {}
    for m in re.finditer(r'(?m)^\t(?:"([^"\n]+)"|([^\s"=]+)) = ?\r?\n\t\{\r?\n', text):
        end = re.compile(r"(?m)^\t\}").search(text, m.end())
        out[m[1] or m[2]] = (m.end(), end.start() if end else len(text))
    return out


_SLOT = re.compile(r'(?m)^\t\t"?([\w.]*vsnd_files(?!_track_name)\w*)"? = ?(?:"([^"]*)"|\r?\n\t\t\[(.*?)^\t\t\]|\[([^\]\n]*)\])', re.S)


def slots(body: str) -> dict[str, list[str]]:
    """Layer -> its .vsnd files."""
    return {m[1]: [m[2]] if m[2] is not None else re.findall(r'"([^"]*)"', m[3] if m[3] is not None else m[4]) for m in _SLOT.finditer(body)}


def bases(body: str, single: bool = False) -> list[str]:
    """The events this one takes its settings from. A list may also take single settings (field_name); those hold no sounds"""
    if m := re.search(r'(?m)^\t\tbase = "([^"]+)"', body):
        return [m[1]]
    m = re.search(r"(?ms)^\t\tbase = ?\r?\n\t\t\[(.*?)^\t\t\]", body)
    return [n[1] for x in re.findall(r"\{(.*?)\}", m[1], re.S) if (single or "field_name" not in x) and (n := re.search(r'event_name = "([^"]+)"', x))] if m else []


def set_slot(text: str, event: str, slot: str, files: list[str], seconds: float = 0) -> str:
    """The same script with other files in one layer of one event."""
    at = events(text).get(event)
    if not at:
        raise KeyError(event)
    body = text[at[0]:at[1]]
    new = f"\t\t{slot} = \n\t\t[\n" + "".join(f'\t\t\t"{f}",\n' for f in files) + "\t\t]"
    m = next((m for m in _SLOT.finditer(body) if m[1] == slot), None)
    body = body[:m.start()] + new + body[m.end():] if m else body + new + "\n"
    if seconds:
        line = re.search(r"(?m)^\t\tvsnd_duration = ([\d.eE+-]+)", body)
        if line and float(line[1]) < seconds:
            body = body[:line.start()] + f"\t\tvsnd_duration = {seconds:.6f}" + body[line.end():]
        elif not line:
            body += f"\t\tvsnd_duration = {seconds:.6f}\n"
    return text[:at[0]] + body + text[at[1]:]


def same_steps(old: str, new: str, steps: frozenset[str]) -> bool:
    """Whether every footstep event reads the same in both scripts."""
    a, b = events(old), events(new)
    flat = lambda t, r: re.sub(r"\s+", " ", t[r[0]:r[1]]) if r else ""  # noqa: E731
    return all(flat(old, a.get(n)) == flat(new, b.get(n)) for n in steps & (a.keys() | b.keys()))


def restore(game: str, text: str, names: frozenset[str]) -> str:
    """`text` with these events as the game has them."""
    a = events(game)
    for n in names & (a.keys() | events(text).keys()):
        b = events(text)
        if n in a and n in b:
            text = text[:b[n][0]] + game[slice(*a[n])] + text[b[n][1]:]
        elif n in b:
            head = text.rfind("\n", 0, text.rfind("=", 0, b[n][0])) + 1
            text = text[:head] + text[text.index("}", b[n][1]) + 1:].lstrip("\r\n")
        else:
            end = text.rstrip().rindex("}")
            text = text[:end] + f'\t"{n}" = \n\t{{\n{game[slice(*a[n])]}\t}}\n' + text[end:]
    return text


def nice(text: str) -> str:
    words = re.sub(r"(?<=[a-z])(?=[A-Z])|[._]+", " ", text).split()
    out = " ".join(w if w.isupper() and len(w) < 4 and w.lower() not in WORDS else WORDS.get(w.lower(), w.lower()) for w in words)
    return out[:1].upper() + out[1:]


def _captions(game: Any) -> list[Path]:
    return [f for d in ("citadel_generated_vo", "citadel_mods", "citadel_heroes", "citadel_gc_mod_names", "citadel_gc_hero_names")
            for f in sorted((game.dir / "resource/localization" / d).glob("*english*"))]


def list_name(game: Any) -> str:
    """The file the finished list is kept in. What is said lies in files of its own beside the game's pak, which Steam may still be updating."""
    return f"sounds_{VERSION}_{zlib.crc32(repr([(f.name, f.stat().st_size, f.stat().st_mtime_ns) for f in _captions(game)]).encode()):08x}.pkl"


def _tokens(game: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    for f in _captions(game):
        out.update(re.findall(r'(?m)^\s*"([^"]+?)(?::n)?"\s+"((?:[^"\\]|\\.)*)"', f.read_text(encoding="utf-8-sig", errors="old_windows")))

    return {k: re.sub(r"\ufffd(?=\w)", "'", v).replace("\ufffd", "…") for k, v in out.items()}


def _blocks(text: str) -> dict[str, str]:
    return {n: text[a:b] for n, (a, b) in events(text).items()}


def _plain(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _file(v: str) -> str:
    return v.lower().replace("\\", "/").removesuffix(".vsnd") + ".vsnd_c"


class _Hero:
    def __init__(self, h: dict[str, Any], block: str, tok: dict[str, str]) -> None:
        self.id, self.name, self.code = h["id"], h["name"], h["id"].removeprefix("hero_")
        self.abilities = {a: tok.get(a, nice(a)) for a in re.findall(r'ESlot_Signature_\d = "(\w+)"', block)}
        self.order = list(self.abilities)
        self.weapons = set(re.findall(r'ESlot_Weapon_Primary = "(\w+)"', block))
        self.words = {_plain(self.name), _plain(self.code), _plain(self.name.removeprefix("The ")), *(_plain(w) for w in self.name.split() if len(w) > 3 and w not in ("Lady", "Grey", "King", "Nurse"))}
        self.words |= {"geist": {"geist"}, "greytalon": {"greytalon"}, "seven": {"seven"}}.get(_plain(self.name), set())


def _hero_group(h: _Hero, event: str, owners: set[str], known: dict[str, str]) -> str:
    parts = event.split(".")
    if STEP.search(event):
        return "Footsteps"
    for a in h.order:
        if a in owners:
            return h.abilities[a]
    if re.search(r"(^|\.)(Wpn\w*|Weapon|Reload|Zoom\w*|BulletWhizby)(\.|$)", event, re.I):
        return "Gun"
    if re.search(r"Melee", event, re.I):
        return "Melee"
    if re.search(r"Movement|Mantle|Slide|(^|\.)Dash(\.Sweetener)?$|LadderStep|WingFlap", event, re.I):
        return "Moving"
    if parts[-1] == "VO":
        return "Voice: hero select and results"
    if m := re.search(r"(?:^|\.)A([1-4])(?:\.|$)", event):
        if int(m[1]) <= len(h.order):
            return h.abilities[h.order[int(m[1]) - 1]]
    if any("weapon" in o for o in owners):
        return "Gun"
    for p in parts[1:]:
        if g := known.get(_plain(p)):
            return g
    text = [_plain(p) for p in parts if _plain(p) not in h.words and len(p) > 3]
    for a, name in h.abilities.items():
        words = [w for w in re.split(r"[^a-z0-9]+", f"{a} {name}".lower()) if len(w) > 3 and w not in ("citadel", "ability") and w not in h.words]
        if any(w in p or p in w for w in words for p in text):
            return name
    return "Other"


def _event_name(event: str, group: str, skip: set[str]) -> str:
    parts = event.split(".")
    while len(parts) > 1 and (_plain(parts[0]) in skip or parts[0].lower() in ("ability", "mods", "tech", "armor", "weapon", "item", "generated", "hero") or re.fullmatch(r"A\d", parts[0])):
        parts.pop(0)
    if group == "Gun" and len(parts) > 1 and parts[0].lower() in ("wpn", "weapon"):
        parts.pop(0)
    return nice(".".join(parts))


def _vo_group(rest: str) -> str:
    return next((g for pat, g in VO_GROUPS if re.match(rf"(?:{pat})", rest)), "Voice: reactions")


def build(game: Any) -> Catalog:
    scripts = [f for f in game.files if f.endswith(".vsndevts_c")]
    source = lambda f, ext: next(game.decompile(f).rglob(ext)).read_text(encoding="utf-8", errors="replace")  # noqa: E731
    with ThreadPoolExecutor(6) as ex:
        texts = dict(zip(scripts, ex.map(lambda f: source(f, "*.vsndevts"), scripts)))
        hero_text, ability_text = ex.map(lambda f: source(f, "*.vdata"), ["scripts/heroes.vdata_c", "scripts/abilities.vdata_c"])
    tok = _tokens(game)
    blocks = _blocks(hero_text)
    heroes = [_Hero(h, blocks.get(h["id"], ""), tok) for h in game.heroes()]
    by_code = {h.code: h for h in heroes}
    owners: dict[str, set[str]] = defaultdict(set)
    for a, body in _blocks(ability_text).items():
        for s in re.findall(r'soundevent:"([^"]+)"', body):
            owners[s].add(a)

    body: dict[str, str] = {}
    where: dict[str, str] = {}
    for f, t in texts.items():
        for n, (a, b) in events(t).items():
            body[n], where[n] = t[a:b], f
    base = {n: bases(b) for n, b in body.items()}
    own = {n: slots(b) for n, b in body.items()}

    def chain(n: str) -> list[str]:
        out, todo = [], [n]
        while todo:
            if (c := todo.pop(0)) in body and c not in out:
                out.append(c)
                todo += base[c]
        return out

    def played(n: str) -> dict[str, tuple[list[str], str]]:
        """Every layer of an event: its files and the event they come from. The nearest event decides."""
        out: dict[str, tuple[list[str], str]] = {}
        for c in chain(n):
            for slot, fs in own[c].items():
                out.setdefault(slot, (fs, c))
        return out

    steps = {n for n in body if any(STEP.search(c) for c in chain(n))}
    steps |= {c for n in steps for _fs, c in played(n).values()}
    locked = {_file(v) for n in steps for fs, _c in played(n).values() for v in fs}
    locked |= {f for f in game.files if f.endswith(".vsnd_c") and STEP_FILE.search(f)}
    locked.discard("sounds/common/null.vsnd_c")
    used: dict[str, list[str]] = defaultdict(list)
    for n, sl in own.items():
        for v in {_file(v) for fs in sl.values() for v in fs}:
            used[v].append(n)

    heirs: dict[tuple[str, str], list[str]] = defaultdict(list)
    for n in body:
        for slot, (_fs, c) in played(n).items():
            if c != n:
                heirs[c, slot].append(n)

    rows: list[Row] = []
    names = {h.code: h.name for h in heroes}
    seen_vo: set[tuple[str, ...]] = set()

    def add(n: str, area: str, group: str, name: str) -> None:
        sl = {slot: fs for slot, (fs, _c) in played(n).items()}
        own_slots = own[n]
        long = next((float(m[1]) for c in chain(n) if (m := re.search(r"(?m)^\t\tvsnd_duration = ([\d.]+)", body[c]))), 0.0)
        if not sl and n not in owners:
            return
        sl = sl or {"vsnd_files": []}
        for slot, fs in sorted(sl.items(), key=lambda kv: kv[0] != "vsnd_files"):
            files = tuple(dict.fromkeys(f for f in map(_file, fs) if f in game.files))
            label = "" if len(sl) == 1 and slot == "vsnd_files" else LAYERS.get(slot) or ("Main sound" if slot == "vsnd_files" else nice(slot.replace("vsnd_files_", "").replace(".track_vsnd_files", "").replace("track_", "layer ")))
            others = tuple(sorted({o for f in files for o in used[f]} - {n}))
            rows.append(Row(f"{where[n]}#{n}#{slot}", name + (f": {label[:1].lower()}{label[1:]}" if label else ""), group, area, files, n, "", n in steps, slot not in own_slots, others, "", long, tuple(heirs.get((n, slot), ()))))

    for f in scripts:
        stem = f.split("/")[-1].removesuffix(".vsndevts_c")
        folder = f.split("/")[1] if f.count("/") > 1 else ""
        mine = [n for n in body if where[n] == f]
        if m := re.fullmatch(r"generated_vo_hero_(\w+)", stem):
            if folder == "vo":
                h = by_code.get(m[1])
                for n in mine:
                    files = tuple(dict.fromkeys(x for v in own[n].values() for x in map(_file, v) if x in game.files))
                    if not files or files in seen_vo:
                        continue
                    seen_vo.add(files)
                    rest = n.lower().removeprefix(m[1] + "_")
                    rest = re.sub(r"^(henry|savannah|wolf|asleep|sleepy)_", "", rest)
                    plain = re.sub(r"_(hero|ping|ability|emote_\w+?|ult)(_zipline)?_(2d|3d|announcer)$", "", rest)
                    plain = " ".join(names.get(w, h.abilities[h.order[int(w[5]) - 1]] if h and re.fullmatch(r"power[1-4]", w) and int(w[5]) <= len(h.order) else w) for w in plain.split("_"))
                    text = tok.get(n, "").replace('\\"', '"')
                    for x in files:
                        rows.append(Row(x, nice(plain), _vo_group(rest) if h else nice(m[1]), h.id if h else "others", (x,), "", text, x in locked))
                continue
        hero = next((h for h in heroes if folder == "hero" and (stem == h.code or _plain(stem) in h.words)), None)
        if hero:
            known: dict[str, set[str]] = defaultdict(set)
            groups = {}
            for n in mine:
                g = next((hero.abilities[a] for a in hero.order if a in owners.get(n, ())), "")
                if g:
                    for p in n.split(".")[1:-1]:
                        if len(p) > 3 and _plain(p) not in hero.words and not GENERIC.search(p):
                            known[_plain(p)].add(g)
            clear = {w: next(iter(g)) for w, g in known.items() if len(g) == 1}
            for n in mine:
                groups[n] = "Footsteps" if n in steps else _hero_group(hero, n, owners.get(n, set()), clear)
            skip = hero.words | {_plain(n.split(".")[0]) for n in mine if n.count(".") > 1}
            for n in mine:
                add(n, hero.id, groups[n], _event_name(n, groups[n], skip))
            continue
        for n in mine:
            h = None
            if stem.startswith("generated_vo_hero_") or stem == "hero_vote_reveal":
                h = next((by_code[c] for c in (p.lower() for p in re.split(r"[._]", n)) if c in by_code), None)
            if h:
                add(n, h.id, "Voice: hero select and results", nice(re.sub(rf"^Generated\.|(?i:\b{h.code}\b)\.?|\.VO$|Hero\.", "", n)) or nice(n))
                continue
            group = SCRIPT_NAMES.get(stem) or nice(stem)
            name = nice(n)
            if n in steps:
                area, group = "everyone", "Footsteps"
            elif folder == "mods":
                area = "items"
                item = next((tok[o] for o in sorted(owners.get(n, ())) if o in tok and o.startswith("upgrade_")), "")
                name = _event_name(n, item, {_plain(w) for w in item.split()})
                group = item or f"Other {group[0].lower()}{group[1:]}"
            elif folder == "npc":
                area = "npcs"
            elif folder == "hero" and stem != "_shared":
                area, group = "others", nice(stem)
            elif stem in ("generated_vo_misc", "new_player_vo") or folder == "vo":
                area = "announcer"
                group = SPEAKERS.get(n.split("_")[-1], group)
            elif stem.startswith("music"):
                area = "music"
            elif stem in ("ui", "ui_temp", "chat_wheel", "cosmetics"):
                area = "menus"
                group = "Shop" if re.search(r"Shop|Quickbuy", n) else group
            elif folder == "ambience" or stem in ("world", "breakables", "world_ambient_emitters", "ambience"):
                area = "world"
            else:
                area = "everyone"
            if area == "announcer" and own[n] and not any(_file(v) in game.files for fs in own[n].values() for v in fs):
                continue
            if area == "announcer" and stem != "new_player_vo" and own[n]:
                files = tuple(dict.fromkeys(x for v in own[n].values() for x in map(_file, v) if x in game.files))
                if len(files) == 1:
                    if files not in seen_vo:
                        seen_vo.add(files)
                        rows.append(Row(files[0], nice(re.sub(r"_[a-z]+$", "", n)), group, area, files, "", tok.get(n, "").replace('\\"', '"'), files[0] in locked))
                    continue
            add(n, area, group, name)

    listed = {f for r in rows for f in r.files}
    for f in sorted(game.files):
        if f.endswith(".vsnd_c") and f not in listed:
            p = f.split("/")
            rows.append(Row(f, nice(p[-1].split(".")[0]), nice(" ".join(p[1:3])) if len(p) > 3 else nice(p[1]), "files", (f,), "", "", f in locked))


    rank = {"Gun": 0, "Melee": 5, "Moving": 6, "Other": 7}
    order = {(h.id, g): 1 + i for h in heroes for i, g in enumerate(h.abilities.values())}
    place = lambda r: order.get((r.area, r.group), rank.get(r.group, 9 if r.group == "Footsteps" else 8 if r.group.startswith("Voice") else 7))  # noqa: E731
    at = {id(r): i for i, r in enumerate(rows)}
    hero_names = {h.id: h.name for h in heroes}
    first = lambda r: (r.area, place(r), r.group, 0 if r.event else 1, r.script, at[id(r)]) if r.event else (r.area, place(r), r.group, 1, "", at[id(r)])  # noqa: E731
    rows.sort(key=first)
    for r in rows:
        r.find = " ".join((r.name, r.text, r.group, r.event, hero_names.get(r.area, ""), *r.files[:4])).lower()
    guarded, todo = set(steps), list(steps)
    while todo:
        new = [b for b in bases(body[todo.pop()], True) if b in body and b not in guarded]
        guarded.update(new)
        todo += new
    return Catalog(rows, frozenset(locked), frozenset(steps), frozenset(guarded))
