"""Hats and other cosmetics out of older Source games that are installed on this PC. Nothing of them is kept in the studio; what the user puts on a hero is"""

from __future__ import annotations

import hashlib
import re
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

import accessories
import modkit
import source1
from tools import steam
import thumb


GAMES = {"Team Fortress 2": ("Team Fortress 2", ("tf", "hl2")), "Left 4 Dead 2": ("Left 4 Dead 2", ("left4dead2", "left4dead2_dlc1", "left4dead2_dlc2", "left4dead2_dlc3")),
         "SourceFilmmaker": ("Source Filmmaker", ("game/usermod", "game/tf", "game/tf_movies", "game/hl2")), "GarrysMod": ("Garry's Mod", ("garrysmod",)),
         "Half-Life 2": ("Half-Life 2", ("hl2_complete", "hl2", "episodic", "ep2")), "Counter-Strike Source": ("Counter-Strike: Source", ("cstrike",)),
         "Portal 2": ("Portal 2", ("portal2",)), "Portal": ("Portal", ("portal",)), "day of defeat source": ("Day of Defeat: Source", ("dod",))}
CLASSES = ("scout", "spy", "sniper", "engineer", "medic", "soldier", "demoman", "heavy", "pyro")
FILES = {"demoman": "demo"}
REGIONS = {"hat": "hat", "whole_head": "hat", "ears": "hat", "sniper_headband": "hat", "pyro_head_replacement": "hat", "disconnected_floating_item": "hat", "glasses": "eyes", "lenses": "eyes",
           "face": "mouth", "beard": "mouth", "medic_pipe": "mouth", "necklace": "neck", "demoman_collar": "neck", "medal": "chest", "soldier_pocket": "chest", "back": "back",
           "scout_backpack": "back", "medigun_backpack": "back", "pyro_tail": "back", "left_shoulder": "shoulder_l", "right_shoulder": "shoulder_r", "belt_misc": "waist", "medic_hip": "waist",
           "heavy_hip": "waist", "engineer_belt": "waist"}
CLOTHES = {"shirt", "pants", "feet", "spy_coat", "soldier_coat", "sniper_vest", "sleeves", "arms", "soldier_legs", "sniper_legs", "scout_pants", "arm_tattoos", "head_skin", "heavy_towel",
           "heavy_bullets", "engineer_left_arm", "grenades", "spy_gloves", "gloves"}


@dataclass
class Item:
    key: str
    name: str
    spot: str
    model: str
    wearer: str = ""
    picture: str = ""


class GameContent:
    def __init__(self, name: str, root: Path, folders: tuple[str, ...]) -> None:
        self.name, self.root = name, root
        self.files = source1.Content([root / f for f in folders])
        self.main = root / folders[0]
        self.tf2 = (self.main / "scripts/items/items_game.txt").is_file()
        self._items: list[Item] | None = None
        self._bodies: dict[str, accessories.Body] = {}


    def items(self, cache: Path) -> list[Item]:
        if self._items is None:
            src = self.main / "scripts/items/items_game.txt" if self.tf2 else next(iter(sorted(self.main.glob("*_dir.vpk"))), self.main)
            st = src.stat()
            f = cache / "cosmetics" / f"{re.sub(r'[^a-z0-9]+', '_', self.name.lower())}_2_{st.st_size:x}_{int(st.st_mtime):x}.json"
            rows = modkit.load_cached(f.with_suffix(".pkl"), lambda: [asdict(i) for i in (self._tf2_items() if self.tf2 else self._models())])
            self._items = [Item(**r) for r in rows]
        return self._items

    def _models(self) -> list[Item]:
        """Any game without a list of cosmetics: all models that stand for themselves."""
        names = {f for f in self.files.names()}
        out = []
        for f in sorted(names):
            if f.endswith(".mdl") and f[:-4] + ".vvd" in names and not re.search(r"gib|_anim|animations|debris|/v_|ragdoll|vehicles|survivors/|infected/|player/", f):
                stem = Path(f).stem
                out.append(Item(f, re.sub(r"[_\s]+", " ", re.sub(r"^w_", "", stem)).strip().capitalize(), "hat" if re.search(r"hat|cap|helmet|mask", stem) else "back", f))
        return out

    def schema(self) -> dict[str, Any]:
        """Team Fortress 2's list of everything one can own."""
        return source1.keyvalues((self.main / "scripts/items/items_game.txt").read_text(encoding="utf-8", errors="replace"))["items_game"]

    def words(self) -> dict[str, str]:
        """The names of things in English."""
        words: dict[str, str] = {}
        for f in (self.main / "resource").glob("tf_english*.txt"):
            raw = f.read_bytes()
            text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", "replace")
            words.update((k.lower(), v) for k, v in re.findall(r'(?m)^\s*"([^"]+)"\s+"((?:[^"\\]|\\.)*)"', text))
        return words

    @staticmethod
    def whole(it: dict[str, Any], g: dict[str, Any], depth: int = 0) -> dict[str, Any]:
        """An item with all that it takes over from its kind."""
        out: dict[str, Any] = {}
        for p in str(it.get("prefab") or "").lower().split() if depth < 6 else []:
            out = _over(out, GameContent.whole((g.get("prefabs") or {}).get(p) or {}, g, depth + 1))
        return _over(out, it)

    def _tf2_items(self) -> list[Item]:
        g, words = self.schema(), self.words()
        have = set(self.files.names())
        out, seen = [], set()
        for num, raw_ in (g.get("items") or {}).items():
            it = self.whole(raw_, g)
            if it.get("item_slot") not in ("head", "misc"):
                continue
            regions = {*(it.get("equip_regions") or {}), str(it.get("equip_region") or "").lower()} - {""}
            if regions & CLOTHES:
                continue
            per = it.get("model_player_per_class") or {}
            for who in [c for c in CLASSES if c in (it.get("used_by_classes") or {})] or list(CLASSES[:1]):
                file = FILES.get(who, who)
                rel = str(per.get(who) or str(per.get("basename") or "").replace("%s", file) or it.get("model_player") or "").replace("\\", "/").lower()
                if rel in have:
                    break
            else:
                continue
            name = words.get(str(it.get("item_name") or "").lstrip("#").lower()) or str(it.get("name") or "")
            spot = next((REGIONS[r] for r in sorted(regions) if r in REGIONS), "")
            if rel in seen or not name or name.startswith("#"):
                continue
            seen.add(rel)
            pic = f"materials/{str(it.get('image_inventory') or '').lower()}.vtf"
            out.append(Item(f"tf2:{num}", name.replace('\\"', '"'), spot, rel, who, pic if pic in have else ""))
        return sorted(out, key=lambda i: i.name.lower())

    def picture(self, it: Item) -> Image.Image | None:
        data = self.files.read(it.picture) if it.picture else None
        try:
            return source1.picture(data) if data else None
        except modkit.ModError:
            return None

    def drawn(self, it: Item, cache: Path) -> Image.Image | None:
        """Its picture for the list: the game's own, or one made from the model."""
        if (im := self.picture(it)) is not None:
            return im
        f = cache / "cosmetics" / f"{hashlib.sha1(f'{self.root}|{it.model}'.encode()).hexdigest()[:16]}.png"
        if f.is_file():
            return Image.open(f)
        meshes = self._meshes(it, source1.model(self.files, it.model))
        if sum(len(m["tri"]) for m in meshes) > 60_000:
            return None
        im = thumb.render(meshes)
        f.parent.mkdir(parents=True, exist_ok=True)
        im.save(f)
        return im


    def _wearer(self, who: str) -> accessories.Body:
        if who not in self._bodies:
            self._bodies[who] = accessories.Body.of_source1(source1.model(self.files, f"models/player/{FILES.get(who, who)}.mdl"))
        return self._bodies[who]

    def convert(self, it: Item) -> tuple[bytes, str, list[float] | None]:
        """(.glb, the spot it belongs to, the same spot in the file)"""
        m = source1.model(self.files, it.model)
        spot, at = it.spot, None
        if it.wearer:
            load = np.zeros(len(m.bones))
            for x in m.meshes:
                np.add.at(load, x.bones.ravel(), x.weights.ravel())
            w = self._wearer(it.wearer)
            homes = [_home(m, i) for i in range(len(load))]
            share = {h: sum(float(load[i]) for i in range(len(load)) if homes[i] == h) for h in set(homes)}
            home = max(share, key=lambda h: share[h])
            along = share[home] / max(load.sum(), 1e-9)
            if not home:
                v = np.concatenate([x.v[:, [2, 0, 1]] for x in m.meshes])
                near = w.names[int(np.linalg.norm(w.at - v.mean(axis=0), axis=1).argmin())]
                home = {"head": "head", "neck": "neck", "pelvis": "pelvis"}.get(near.removeprefix("bip_"), "spine")
            by_bone = {"head": "hat", "spine": "back", "pelvis": "waist", "neck": "neck", "hand_l": "hand_l", "hand_r": "hand_r", "arm_l": "shoulder_l", "arm_r": "shoulder_r"}
            if along < 0.8 or home not in by_bone:
                raise modkit.ModError(f"\"{it.name}\" is a piece of clothing that bends with its wearer, so it can't be put on another body.")
            if home == "head" and spot not in ("hat", "eyes", "mouth") or home != "head" and spot in ("", "hat", "eyes", "mouth"):
                spot = by_bone[home]
            if spot == "back" and not it.spot:
                v = np.concatenate([x.v[:, 2] for x in m.meshes])
                spot = "chest" if v.mean() > w.at[accessories._bone(w.names, "chest")][0] + 2 else "back"
            s = w.spot(spot)
            at = [*map(float, s.at), s.size]
        return source1.glb(self._meshes(it, m), {"name": it.name, "from": self.name}), spot or "hat", at

    def _meshes(self, it: Item, m: source1.Model) -> list[dict[str, Any]]:
        out = []
        for x in m.meshes:
            k = source1.material(self.files, x.material, m.folders)
            axes = [2, 0, 1] if it.wearer else [0, 1, 2]
            out.append({"name": x.material, "v": x.v[:, axes], "n": x.n[:, axes], "uv": x.uv, "tri": x.tri, "color": k.get("color"), "normal": k.get("normal"),
                        "alpha": k.get("alpha"), "both": k.get("both"), "rough": 0.55 if k.get("shine") else 0.8})
        return out

    def take(self, it: Item) -> dict[str, Any]:
        """Into the project's files, as the "model" of a part."""
        data, spot, at = self.convert(it)
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "accessory.glb"
            f.write_bytes(data)
            kept = modkit.keep_import(f, it.name)
        return {"file": kept, "add": True, "spot": spot, **({"from": at} if at else {})}


def _over(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    out = dict(a)
    for k, v in b.items():
        out[k] = _over(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def _home(m: source1.Model, bone: int) -> str:
    """The part of the body a bone belongs to; the many little ones of straps and feathers hang on it."""
    while bone >= 0:
        n = m.bones[bone].lower()
        side = "_l" if re.search(r"_l(_|$)|left", n) else "_r" if re.search(r"_r(_|$)|right", n) else ""
        for pat, home in ((r"bip_head", "head"), (r"bip_neck", "neck"), (r"bip_(hand|thumb|index|middle|ring|pinky)", "hand" + side), (r"bip_(upperarm|collar)|^(prp_)?shoulder", "arm" + side),
                          (r"bip_lowerarm", "lower" + side), (r"bip_spine", "spine"), (r"bip_pelvis", "pelvis"), (r"bip_(hip|knee|foot|toe)", "leg" + side)):
            if re.search(pat, n):
                return home
        bone = m.parents[bone]
    return ""


def installed(manifest: dict[str, Any] | None = None) -> list[GameContent]:
    """The games found in Steam's libraries, and the one set by hand."""
    out: dict[str, GameContent] = {}
    tf = str(((manifest or {}).get("paths") or {}).get("tf2_dir") or "")
    if tf and Path(tf).is_dir():
        out["Team Fortress 2"] = GameContent("Team Fortress 2", Path(tf).parent, (Path(tf).name, "hl2"))
    for lib in steam.libraries():
        for folder, (name, parts) in GAMES.items():
            root = lib / "steamapps/common" / folder
            if name not in out and any(next((root / p).glob("*_dir.vpk"), None) for p in parts if (root / p).is_dir()):
                out[name] = GameContent(name, root, parts)
    return [out[n] for n in sorted(out, key=lambda n: n != "Team Fortress 2") if out[n].files.roots]


__all__ = ["GameContent", "Item", "installed"]
