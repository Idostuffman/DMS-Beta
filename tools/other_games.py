"""What other games on this PC and the user's own folders have for a mod: things to wear, weapons, characters, animations, sounds and pictures."""

from __future__ import annotations

import functools
import hashlib
import json
import re
import struct
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

import numpy as np
from PIL import Image

import accessories
import cosmetics
from tools import anim_core, extract_tf2_taunts
import modkit
import source1
from tools import steam
import thumb

KINDS = {"wear": "Things to wear", "weapons": "Weapons", "characters": "Characters", "models": "Models", "animations": "Animations", "sounds": "Sounds", "pictures": "Pictures"}
MODELS, SOUNDS, PICTURES = (".glb", ".gltf", ".fbx", ".obj", ".blend", ".stl", ".ply"), (".wav", ".mp3", ".ogg", ".flac", ".m4a"), (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tga")
CALLED = {"demo": "Demoman", "demoman": "Demoman", "vo": "Voices", "ui": "Menus", "mvm": "Mann vs. Machine"}
VERSION = 4
BIG = 90_000
_TF2_TAUNT_ALIASES = (
    ("taunt_flag_", "backpack/workshop/player/items/all_class/taunt_flying_colors/taunt_flying_colors"),
    ("taunt_hifive", "backpack/player/items/all_class/taunt_highfive"),
    ("taunt_chicken", "backpack/player/items/all_class/taunt_deep_fried"),
    ("taunt_wheely", "backpack/player/items/all_class/taunt_moped"),
    ("taunt_vehicle_allclass", "backpack/player/items/all_class/taunt_bumpercar"),
    ("taunt_cyoa_pda", "backpack/player/items/cyoa_pda/cyoa_pda"),
    ("taunt_bubbles", "backpack/weapons/c_models/c_rainblower/c_rainblower"),
    ("taunt_lollichop", "backpack/weapons/c_models/c_lollichop/c_lollichop"),
    ("taunt_scorch_shot", "backpack/workshop/weapons/c_models/c_scorch_shot/c_scorch_shot"),
    ("taunt_drg_melee", "backpack/workshop/weapons/c_models/c_drg_wrenchmotron/c_drg_wrenchmotron"),
    ("taunt_come_and_get_me", "backpack/weapons/c_models/c_wooden_bat/c_wooden_bat"),
)
_SPLIT_WORDS = ("laughshort", "laughlong", "laughhappy", "laughevil", "battlecry", "meleedare", "painsharp", "paincriticaldeath", "paincrticialdeath", "painsevere",
                "specialcompleted", "cheers", "jeers", "positivevocalization", "negativevocalization", "niceshot", "goodjob", "headshot", "domination", "revenge",
                "autodejectedtie", "autocappedcontrolpoint", "autocappedintelligence", "standonthepoint", "cartmoving", "mediccharged", "needteleporter", "needdispenser", "needsentry")


SHUT = {"Half-Life": ("Half-Life", ("valve/halflife.wad", "valve/pak0.pak"), "Its models are of an older kind."),
        "Black Mesa": ("Black Mesa", ("bms/bms_misc_dir.vpk",), "Its models are of a kind of its own."),
        "Counter-Strike Global Offensive": ("Counter-Strike 2", ("game/csgo/pak01_dir.vpk",), "Its files are packed in another way."),
        "dota 2 beta": ("Dota 2", ("game/dota/pak01_dir.vpk",), "Its files are packed in another way."),
        "Half-Life Alyx": ("Half-Life: Alyx", ("game/hlvr/pak01_dir.vpk",), "Its files are packed in another way.")}


@dataclass
class Entry:
    key: str
    name: str
    kind: str
    group: str = ""
    file: str = ""
    picture: str = ""
    who: str = ""
    move: str = ""
    spot: str = ""
    seconds: float = 0.0


def words(stem: str) -> str:
    """A file's name in words."""
    s = re.sub(r"(?<=[a-z])(?=\d)", " ", re.sub(r"[_\-\s@]+", " ", stem)).strip()
    return s[:1].upper() + s[1:]


def _who(name: str) -> str:
    return CALLED.get(name, name.capitalize())


def stands(bones: list[str]) -> tuple[int, int, int, int] | None:
    """The head, a foot, and the left and right hand of a body, or None for what has none."""
    ids = [next((i for i, b in enumerate(bones) if re.search(p, b, re.I)), None) for p in (r"head", r"(foot|toe)", r"hand_l|l_hand|left_?hand", r"hand_r|r_hand|right_?hand")]
    return None if None in ids else tuple(ids)


class Shop:
    """One source: a game, or a folder of the user's."""
    name = ""
    own = False

    def kinds(self) -> list[str]:
        raise NotImplementedError

    def entries(self, kind: str) -> list[Entry]:
        raise NotImplementedError

    def picture(self, e: Entry) -> Image.Image | None:
        raise NotImplementedError

    def file(self, e: Entry) -> Path:
        """The entry as an ordinary file that the studio can import."""
        raise NotImplementedError


class Game(Shop):
    def __init__(self, content: cosmetics.GameContent) -> None:
        self.content, self.name = content, content.name
        self.files, self.sounds = content.files, source1.Content(content.files.roots, sounds=True)
        self.tf2 = content.tf2
        self._lists: dict[str, list[Entry]] = {}
        self._schema: dict[str, Any] | None = None
        self._mdl_bones: dict[str, list[dict[str, Any]]] = {}

    def kinds(self) -> list[str]:
        return ["wear", "weapons", "characters", "animations", "sounds", "pictures"] if self.tf2 else ["models", "characters", "sounds", "pictures"]


    def _stamp(self) -> str:
        """Another one after every update of the game."""
        files = [f for r in self.files.roots for f in (*sorted(r.glob("*_dir.vpk")), r / "scripts/items/items_game.txt") if f.is_file()]
        return hashlib.sha1("|".join(f"{f}{(s := f.stat()).st_size}{int(s.st_mtime)}" for f in files).encode()).hexdigest()[:12]

    def entries(self, kind: str) -> list[Entry]:
        if kind not in self._lists:
            f = modkit.CACHE / "other_games" / f"{re.sub(r'[^a-z0-9]+', '_', self.name.lower())}_{self._stamp()}_{kind}_{VERSION}.pkl"
            self._lists[kind] = [Entry(**r) for r in modkit.load_cached(f, lambda: [asdict(e) for e in getattr(self, "_" + kind)()])]
        return self._lists[kind]

    def _wear(self) -> list[Entry]:
        return [Entry(f"wear:{i.key}", i.name, "wear", i.spot, i.model, i.picture, i.wearer, spot=i.spot) for i in self.content.items(modkit.CACHE)]

    def _models(self) -> list[Entry]:
        return [Entry(f"models:{i.key}", i.name, "models", "", i.model, spot=i.spot) for i in self.content.items(modkit.CACHE)]

    def _tf2(self) -> tuple[dict[str, Any], dict[str, str]]:
        if self._schema is None:
            self._schema = {"g": self.content.schema(), "words": self.content.words()}
        return self._schema["g"], self._schema["words"]

    def _weapons(self) -> list[Entry]:
        g, said = self._tf2()
        have, out, seen = set(self.files.names()), [], set()
        for num, raw in (g.get("items") or {}).items():
            it = self.content.whole(raw, g)
            if it.get("item_slot") not in ("primary", "secondary", "melee", "pda", "building") or not str(it.get("item_class") or "").startswith(("tf_weapon", "saxxy")):
                continue
            rel = str(it.get("model_world") or it.get("model_player") or next(iter((it.get("model_player_per_class") or {}).values()), "")).replace("\\", "/").lower()
            name = said.get(str(it.get("item_name") or "").lstrip("#").lower()) or ""
            if rel not in have or rel in seen or not name or name.startswith("#"):
                continue
            seen.add(rel)
            pic = f"materials/{str(it.get('image_inventory') or '').lower()}.vtf"
            who = [c for c in cosmetics.CLASSES if c in (it.get("used_by_classes") or {})]
            out.append(Entry(f"weapons:{num}", name.replace('\\"', '"'), "weapons", _who(who[0]) if len(who) == 1 else "Several", rel, pic if pic in have else ""))
        return sorted(out, key=lambda e: e.name.lower())

    def _characters(self) -> list[Entry]:
        names = set(self.files.names())
        out: list[Entry] = []
        for f in sorted(names):
            m = re.fullmatch(r"models/(player|bots|survivors|infected|humans|combine_\w+|zombie|police\w*|alyx|barney|kleiner|eli|gman|breen|monk|mossman)/(?:[\w-]+/)*([\w-]+)\.mdl", f)
            if not m or f[:-4] + ".vvd" not in names or re.search(r"anim|gib|/items/|parts|ragdoll|_hands|_arms|attachment|decapitat|boss_gib|/v_", f):
                continue
            if m[1] == "player" and self.tf2 and (f.count("/") > 2 or m[2] not in (*cosmetics.CLASSES, "demo")):
                continue
            d = self.files.read(f)
            if not d or d[:4] != b"IDST" or stands(source1.bones(d)[0]) is None:
                continue
            out.append(Entry(f"characters:{f}", _who(m[2]) if m[1] == "player" else words(re.sub(r"^bot_", "robot_", m[2])), "characters", "Robots and monsters" if m[1] == "bots" else "People", f))
        for e in out:
            if sum(x.name == e.name for x in out) > 1:
                e.who = Path(e.file).parent.name
        for e in out:
            e.name, e.who = e.name + (f", {words(e.who).lower()}" if e.who else ""), ""
        return sorted(out, key=lambda e: (e.group != "People", e.name.lower()))

    @staticmethod
    def _pick_vtf(inv: str, pictures: set[str], large: bool = True) -> str:
        inv = inv.replace("\\", "/").lower().strip()
        if not inv:
            return ""
        sufs = ("_large.vtf", ".vtf") if large else (".vtf", "_large.vtf")
        for suf in sufs:
            p = f"materials/{inv}{suf}"
            if p in pictures:
                return p
        return ""

    def _taunt_icon_matcher(self, g: dict[str, Any], pictures: set[str], large: bool = True) -> Callable[[str, str], str]:
        exact_map: dict[tuple[str, str], str] = {}
        stem_rules: list[tuple[str, str, set[str]]] = []
        for raw in (g.get("items") or {}).values():
            it = self.content.whole(raw, g)
            if "taunt" not in str(raw.get("prefab") or "").lower() and it.get("item_slot") != "taunt" and not it.get("taunt"):
                continue
            pic = self._pick_vtf(str(it.get("image_inventory") or ""), pictures, large=large)
            if not pic:
                continue
            scenes = (it.get("taunt") or {}).get("custom_taunt_scene_per_class") or {}
            stems: set[str] = set()
            for who, v in scenes.items():
                for p in (v.values() if isinstance(v, dict) else [v]):
                    base = re.split(r"[/\\]", str(p))[-1].lower().removesuffix(".vcd")
                    exact_map[(who, base)] = pic
                    st = re.sub(r"_(?:intro|start|outro|exit|end|loop|idle|a|b)\d*$", "", re.sub(r"^(?:taunt_?)?(?:the_?)?", "", base))
                    st_clean = re.sub(r"[^a-z0-9]", "", st)
                    if len(st_clean) >= 3 and not st_clean.isdigit():
                        stems.add(st_clean)
            inv_base = str(it.get("image_inventory") or "").replace("\\", "/").lower().rsplit("/", 1)[-1]
            inv_clean = re.sub(r"[^a-z0-9]", "", re.sub(r"^(?:all_|taunt_?)?(?:the_?)?", "", re.sub(r"_taunt$", "", inv_base)))
            if len(inv_clean) >= 4 and inv_clean not in ("eotl", "heroic"):
                stems.add(inv_clean)
            for st in stems:
                stem_rules.append((st, pic, set(scenes.keys())))
        stem_rules.sort(key=lambda r: (-len(r[0]), r[0]))
        alias_rules = [(pref, p) for pref, inv in _TF2_TAUNT_ALIASES if (p := self._pick_vtf(inv, pictures, large=large))]

        def icon_for(who: str, anim_name: str) -> str:
            if "taunt" not in anim_name.lower():
                return ""
            bare = re.sub(r"^@?(?:layer_)?", "", anim_name.lower())
            if p := exact_map.get((who, bare)):
                return p
            for pref, p in alias_rules:
                if bare.startswith(pref):
                    return p
            ap = re.sub(r"[^a-z0-9]", "", re.sub(r"^(?:taunt_?)?(?:the_?)?", "", bare))
            for pass_own in (True, False):
                for st, p, clss in stem_rules:
                    if pass_own and who not in clss:
                        continue
                    if (len(st) >= 4 and st in ap) or (len(st) == 3 and (ap == st or ap.startswith(st))):
                        return p
            return ""

        return icon_for

    def _animations(self) -> list[Entry]:
        g, said = self._tf2()
        have: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for who in cosmetics.CLASSES:
            stem = cosmetics.FILES.get(who, who)
            for f in (f"models/player/{stem}_animations.mdl", f"models/workshop/player/animations/{stem}_workshop_animations.mdl"):
                if d := self.files.read(f):
                    have[who, f] = extract_tf2_taunts.full_animations(d)
        out: list[Entry] = []

        def add(name: str, group: str, who: str, f: str, a: dict[str, Any], pic: str = "") -> None:
            out.append(Entry(f"animations:{len(out)}:{who}:{a['name']}", name, "animations", group, f, pic, who, a["name"], seconds=a["duration"]))

        plain = lambda s: re.sub(r"[^a-z0-9]", "", re.sub(r"^(?:layer_)?(?:taunt_?)?(?:the_?)?", "", s.lower().lstrip("@")))  # noqa: E731
        pictures = set(self.files.names())
        icon_for = self._taunt_icon_matcher(g, pictures, large=True)
        for raw in (g.get("items") or {}).values():
            it = self.content.whole(raw, g)
            if "taunt" not in str(raw.get("prefab") or "").lower() and it.get("item_slot") != "taunt" and not it.get("taunt"):
                continue
            name = re.sub(r"^Taunt: |\s*Taunt$", "", said.get(str(it.get("item_name") or "").lstrip("#").lower()) or str(it.get("name") or ""))
            pic = self._pick_vtf(str(it.get("image_inventory") or ""), pictures, large=True)
            scenes = (it.get("taunt") or {}).get("custom_taunt_scene_per_class") or {}
            for who in [c for c in cosmetics.CLASSES if c in scenes]:
                v = scenes[who]
                bases = [re.split(r"[/\\]", str(p))[-1].lower().removesuffix(".vcd") for p in (v.values() if isinstance(v, dict) else [v])]
                stems = [plain(re.sub(r"_(?:intro|start|outro|exit|end|loop|idle|a|b)\d*$", "", b)) for b in bases]
                hit = {}
                for (c, f), rows in have.items():
                    if c != who:
                        continue
                    for a in rows:
                        bare = re.sub(r"^@?(?:layer_)?", "", a["name"].lower())
                        ap = plain(a["name"])
                        if bare in bases or any((len(s) >= 4 and s in ap) or (len(s) == 3 and (ap == s or ap.startswith(s))) for s in stems):
                            hit[a["name"]] = (f, a)
                for n, (f, a) in hit.items():
                    piece = re.search(r"_(intro|start|outro|exit|end|success\w*|win|lose|loop|idle)\d*(?:_|$)", n)
                    add(name + (f" ({piece[1]})" if piece and len(hit) > 1 else ""), "Taunts", who, f, a, pic)
                if hit:
                    break
        for (who, f), rows in have.items():
            for a in rows:
                add(words(re.sub(r"^layer_", "", a["name"].lstrip("@"))), _who(who), who, f, a, icon_for(who, a["name"]))
        for name in {e.name for e in out if e.group == "Taunts"}:
            same = [e for e in out if e.group == "Taunts" and e.name == name]
            for i, e in enumerate(same if len(same) > 1 else []):
                e.name = f"{name} {i + 1}"
        return sorted(out, key=lambda e: (e.group != "Taunts", e.group, e.name.lower()))

    def _sound_labels(self) -> dict[str, str]:
        """Map normalized sound paths to readable titles from game_sounds scripts and closecaptions."""
        labels: dict[str, str] = {}
        for fn in self.files.names():
            if not (fn.startswith("scripts/game_sounds") and fn.endswith(".txt")):
                continue
            raw = self.files.read(fn)
            if not raw:
                continue
            txt = raw.decode("utf-8", errors="replace")
            for m in re.finditer(r'^"([^"]+)"\s*\{([^}]*(?:\{[^}]*\}[^}]*)*)\}', txt, re.M):
                ev = m[1].strip()
                title = words(re.sub(r"^(?:Weapon|Player|Taunt|VO|Announcer|Ambient|UI|MVM|Bot)[._]", "", ev).replace(".", " "))
                for w in re.findall(r'"wave"\s+"([^"]+)"', m[2]):
                    rel = "sound/" + w.replace("\\", "/").lstrip("*#@><^$!").lstrip("/").lower()
                    labels.setdefault(rel, title)
        for cand in (self.files.read("resource/closecaption_english.txt"),):
            if not cand:
                continue
            txt = cand.decode("utf-16-le" if cand[:2] == b"\xff\xfe" else "utf-8", errors="replace")
            for k, val in re.findall(r'"([^"]+)"\s+"([^"]+)"', txt):
                if ".mp3" in k or ".wav" in k:
                    rel = "sound/" + k.lstrip("#").replace("\\", "/").lower()
                    clean = re.sub(r"<[^>]+>", "", val).replace("\n", " ").strip()
                    if clean:
                        labels[rel] = clean[:60].rsplit(" ", 1)[0] if len(clean) > 60 else clean
        return labels

    @staticmethod
    def _clean_sound_name(stem: str, group: str, label: str = "") -> str:
        s = label or stem
        if not label:
            low = s.lower()
            for tok in _SPLIT_WORDS:
                if tok in low:
                    spaced = re.sub(r"(laugh|battle|melee|pain|special|positive|negative|nice|good|head|auto|stand|cart|medic|need)(?=[a-z])", r"\1 ", tok)
                    spaced = spaced.replace("crticial", "critical").replace("criticaldeath", "critical death").replace("vocalization", "").replace("thepoint", "the point").replace("moving", " moving")
                    low = low.replace(tok, f" {spaced} ")
            s = words(low)
        if group and group not in ("Other", "Other voices", "Music") and s.lower().startswith(group.lower() + " "):
            rest = s[len(group) + 1:].strip()
            if rest:
                s = rest[:1].upper() + rest[1:]
        return s.replace("/", " ").strip()

    def _sounds(self) -> list[Entry]:
        labels = self._sound_labels()
        out = []
        for f in sorted({n for c in (self.sounds, self.files) for n in c.names() if n.startswith("sound/") and n.endswith((".wav", ".mp3"))}):
            parts, stem = f.split("/")[1:-1], Path(f).stem
            voice = bool(parts) and parts[0] == "vo"
            first = stem.split("_")[0]
            group = (_who(first) if first in (*cosmetics.CLASSES, "demoman", "announcer") else "Other voices") if voice else \
                "Music" if re.search(r"music|gamestartup|soundtrack|conga|taunt.*music", f) else _who(parts[0].removesuffix("_mp3")) if parts else "Other"
            out.append(Entry(f"sounds:{f}", self._clean_sound_name(stem, group, labels.get(f, "")), "sounds", group, f))
        few = {g for g in {e.group for e in out} if sum(e.group == g for e in out) < 12}
        for e in out:
            e.group = "Other" if e.group in few else e.group
        return out

    def _pictures(self) -> list[Entry]:
        out = []
        for f in sorted(set(self.files.names())):
            m = re.fullmatch(r"materials/(signs|decals|overlays|patterns|vgui|console)/(.+)\.vtf", f)
            if m and not re.search(r"normal|_n$|_nrm|bump|mask|exponent|_exp$|warp|envmap|_height|blend|_ref$|dudv|_lod|phong|gradient|noise|shot|blood|splash|scorch|bullet", m[2]):
                group = {"signs": "Signs and posters", "decals": "Signs and posters", "overlays": "Signs and posters", "patterns": "Weapon paints and stickers"}.get(m[1], "Menus")
                out.append(Entry(f"pictures:{f}", words(m[2].split("/")[-1]), "pictures", group, f))
        first = {"Signs and posters": 0, "Weapon paints and stickers": 1}
        return sorted(out, key=lambda e: (first.get(e.group, 2), not e.file.startswith("materials/signs")))


    def _item(self, e: Entry) -> cosmetics.Item:
        return cosmetics.Item(e.key.partition(":")[2], e.name, e.spot, e.file, e.who, e.picture)

    def picture(self, e: Entry) -> Image.Image | None:
        if e.kind == "sounds":
            return None
        if e.kind == "pictures" or e.picture:
            data = self.files.read(e.picture or e.file)
            return source1.picture(data) if data else None
        if e.kind == "animations":
            f = modkit.CACHE / "other_games" / f"pose_{hashlib.sha1(f'{self.content.root}|{e.file}|{e.move}'.encode()).hexdigest()[:16]}.png"
            if not f.is_file():
                mdl = self.files.read(e.file)
                if not mdl:
                    return None
                bones = self._mdl_bones.get(e.file)
                if bones is None:
                    bones = self._mdl_bones[e.file] = extract_tf2_taunts.parse_mdl_bones(mdl)
                try:
                    _fps, _n, frames = extract_tf2_taunts.decode_mdl_anim(mdl, bones, e.move)
                except Exception:  # noqa: BLE001
                    return None
                if not frames:
                    return None
                mid = frames[len(frames) // 2]
                rig_bones = [{**b, "rot": extract_tf2_taunts.euler_rad_to_quat(*b["rot"])} for b in bones]
                lp = np.array([[p for p, _q in mid]], dtype=np.float64)
                lq = np.array([[q for _p, q in mid]], dtype=np.float64)
                wp, _ = anim_core.rig_for(rig_bones).fk(lp, lq)
                f.parent.mkdir(parents=True, exist_ok=True)
                thumb.render_pose([b["name"] for b in bones], [b["parent"] for b in bones], wp[0]).save(f)
            return Image.open(f)
        f = modkit.CACHE / "other_games" / f"{hashlib.sha1(f'{self.content.root}|{e.file}'.encode()).hexdigest()[:16]}.png"
        if not f.is_file():
            meshes = self._meshes(e)[0]
            if sum(len(m["tri"]) for m in meshes) > BIG:
                return None
            f.parent.mkdir(parents=True, exist_ok=True)
            thumb.render(meshes).save(f)
        return Image.open(f)

    def _meshes(self, e: Entry) -> tuple[list[dict[str, Any]], source1.Model, np.ndarray]:
        m = source1.model(self.files, e.file)
        turn = np.eye(3)
        if e.kind == "characters" and (ids := stands(m.bones)):
            head, foot, left, right = (m.at(i) for i in ids)
            up, side = (np.eye(3)[(k := int(abs(d).argmax()))] * np.sign(d[k]) for d in (head - foot, left - right))
            if abs(up @ side) < 0.5:
                turn = np.stack([np.cross(side, up), side, up])
        out = []
        for x in m.meshes:
            k = source1.material(self.files, x.material, m.folders)
            out.append({"name": x.material, "v": x.v @ turn.T, "n": x.n @ turn.T, "uv": x.uv, "tri": x.tri, "bones": x.bones, "weights": x.weights, "color": k.get("color"),
                        "normal": k.get("normal"), "alpha": k.get("alpha"), "both": k.get("both"), "rough": 0.55 if k.get("shine") else 0.8})
        return out, m, turn

    def take(self, e: Entry) -> dict[str, Any]:
        """Something to wear, for a hero's part."""
        return self.content.take(self._item(e))

    def taunt(self, e: Entry) -> dict[str, Any]:
        """An animation, as the studio plays it."""
        return {"id": "anim", "title": e.name, "source_type": "tf2_mdl", "tf2_mdl": e.file, "tf2_anim": e.move, "hide_props": True, "from": self.name}

    def file(self, e: Entry) -> Path:
        ext = {"sounds": Path(e.file).suffix, "pictures": ".png"}.get(e.kind, ".glb")
        stem = Path(e.file).stem if e.kind == "sounds" else e.name
        f = modkit.CACHE / "other_games" / "files" / hashlib.sha1(f"{VERSION}{self.name}{e.key}".encode()).hexdigest()[:12] / f"{safe(f'{self.name} {stem}')}{ext}"
        if f.is_file():
            return f
        if e.kind == "sounds":
            data = self.sounds.read(e.file) or self.files.read(e.file)
        elif e.kind == "pictures":
            raw = self.files.read(e.file)
            if raw:
                f.parent.mkdir(parents=True, exist_ok=True)
                source1.picture(raw).save(f)
                return f
            data = None
        else:
            meshes, m, turn = self._meshes(e)
            data = source1.glb(meshes, {"name": e.name, "from": self.name}, source1.joints(m, turn) if e.kind == "characters" else None)
        if not data:
            raise modkit.ModError(f"{e.name} could not be read from {self.name}. Let Steam check the game's files (Properties, Installed Files, Verify).")
        modkit.save_bytes(f, data)
        return f


class Folder(Shop):
    """Models, sounds and pictures the user has collected in a folder."""
    own = True

    def __init__(self, root: Path) -> None:
        self.root, self.name = root, root.name or str(root)

    def kinds(self) -> list[str]:
        return ["models", "sounds", "pictures"]

    def entries(self, kind: str) -> list[Entry]:
        ends = {"models": MODELS, "sounds": SOUNDS, "pictures": PICTURES}[kind]
        out = []
        for d, _dirs, files in self.root.walk():
            for n in files:
                if n.lower().endswith(ends) and len(out) < 20_000:
                    f = d / n
                    out.append(Entry(f"{kind}:{f}", words(f.stem), kind, "" if d == self.root else d.relative_to(self.root).parts[0], str(f)))
        return sorted(out, key=lambda e: e.name.lower())

    def picture(self, e: Entry) -> Image.Image | None:
        f = Path(e.file)
        if e.kind == "pictures":
            return Image.open(f)
        if e.kind != "models":
            return None
        s = f.stat()
        kept = modkit.CACHE / "other_games" / f"{hashlib.sha1(f'{f}|{s.st_size}|{s.st_mtime}'.encode()).hexdigest()[:16]}.png"
        if not kept.is_file():
            im = accessories.draw(f, modkit.blender_exe())
            kept.parent.mkdir(parents=True, exist_ok=True)
            im.save(kept)
        return Image.open(kept)

    def file(self, e: Entry) -> Path:
        if not Path(e.file).is_file():
            raise modkit.ModError(f"{Path(e.file).name} is not in its folder any more.")
        return Path(e.file)


def safe(name: str) -> str:
    return " ".join(re.sub(r"[^\w .'()-]+", " ", name).split()).strip(". ")[:90]


def is_game(folder: Path) -> bool:
    return any(folder.glob("*_dir.vpk")) and any((folder / n).exists() for n in ("gameinfo.txt", "scripts", "resource", "materials"))


def shop_for(folder: Path) -> Shop:
    """For a folder the user picked: a game's, or one with files of his own."""
    for at in (folder, *(d for d in sorted(folder.iterdir()) if d.is_dir())):
        if is_game(at):
            return Game(cosmetics.GameContent(folder.name, folder, (str(at.relative_to(folder)),)))
    return Folder(folder)


def found(manifest: dict[str, Any] | None = None) -> list[Shop]:
    """The games that are really here; what Steam leaves behind of a game that was removed has no packs."""
    return [Game(c) for c in cosmetics.installed(manifest) if c.files.packs]


def shut() -> list[tuple[str, str]]:
    """(name, why) for games that are here and can't be read."""
    out = {}
    for lib in steam.libraries():
        for folder, (name, there, why) in SHUT.items():
            if any((lib / "steamapps/common" / folder / t).is_file() for t in there):
                out[name] = why
    return list(out.items())


NAMES = [n for n, _f in cosmetics.GAMES.values()]


def origin(file: str) -> str:
    """The game a file of a mod came from. It stands in the models, and at the start of every name."""
    try:
        with modkit.source_path(file).open("rb") as f:
            head = f.read(20)
            if head[:4] == b"glTF":
                g = json.loads(f.read(struct.unpack_from("<I", head, 12)[0]))
                if game := str((g.get("extras") or {}).get("from") or ""):
                    return game
    except (OSError, ValueError, modkit.ModError, struct.error, AttributeError):
        pass
    stem = Path(file).name
    return next((n for n in NAMES if stem.startswith(re.sub(r"[^A-Za-z0-9_-]+", "_", n) + "_")), "")


def used(edits: list[dict[str, Any]]) -> dict[str, list[str]]:
    """{game: names of its things} in these changes."""
    out: dict[str, list[str]] = {}

    def add(game: str, name: str) -> None:
        if game and name not in out.setdefault(game, []):
            out[game].append(name)

    def files(o: Any, name: str) -> None:
        if isinstance(o, dict):
            if o.get("source_type") == "tf2_mdl":
                add("Team Fortress 2", str(o.get("title") or name))
            name = str(o.get("name") or name)
            for v in o.values():
                files(v, name)
        elif isinstance(o, list):
            for v in o:
                files(v, name)
        elif isinstance(o, str) and re.search(r"_[0-9a-f]{8}(\.\w+$|/)", o) and (game := origin(o)):
            stem = re.sub(r"_[0-9a-f]{8}$", "", Path(o).stem).replace("_", " ")
            add(game, stem.removeprefix(re.sub(r"[^A-Za-z0-9_-]+", " ", game)).strip() if stem.startswith(re.sub(r"[^A-Za-z0-9_-]+", " ", game)) else name or stem)

    for e in edits:
        files({k: v for k, v in e.items() if k != "scene"}, "")
    return out


@functools.lru_cache(maxsize=2)
def _cached_tf2_taunt_icons(root_str: str) -> tuple[source1.Content, Callable[[str, str], str]] | None:
    root = Path(root_str)
    if not root.is_dir():
        return None
    try:
        game = Game(cosmetics.GameContent("Team Fortress 2", root, ("tf",)))
        g, _said = game._tf2()
        return game.files, game._taunt_icon_matcher(g, set(game.files.names()), large=False)
    except Exception:  # noqa: BLE001
        return None


def tf2_taunt_icons(tf2_dir: str | Path) -> tuple[source1.Content, Callable[[str, str], str]] | None:
    """(TF2 file content, (class_name, anim_name) -> VTF path) for TF2 taunt icons, or None if unavailable."""
    if not tf2_dir:
        return None
    p = Path(tf2_dir)
    if p.name.lower() == "tf":
        p = p.parent
    return _cached_tf2_taunt_icons(str(p.resolve()))


__all__ = ["Entry", "Folder", "Game", "KINDS", "Shop", "found", "origin", "shop_for", "shut", "tf2_taunt_icons", "used", "words"]
