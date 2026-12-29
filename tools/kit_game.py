"""Reading Deadlock: heroes, models, materials, skeletons, sounds and pictures out of its files."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import struct
import subprocess
import threading
from pathlib import Path
from typing import Any
from tools import cache_care
import extract_abrams_skel
import sound_catalog
from tools import taunt_studio_pipeline as pipe
import compile_words
from kit_base import CACHE, ModError, NO_WINDOW, load_cached, move_into_place, save_bytes, slug, unpacked


OBJECT_GROUPS = ("Troopers and creatures", "Abilities and weapons", "Pickups and objects", "Hideout", "Map and scenery")
_THINGS = {
    **{f"{t}_{k}": f"{n} ({t.capitalize()})" for t in ("amber", "sapphire") for k, n in (("trooper_01", "Trooper"), ("trooper_01_melee", "Trooper with club"), ("medic_01", "Medic trooper"))},
    **{f"{k}_{t}": f"{n} ({t.capitalize()})" for t in ("amber", "sapphire") for k, n in (("patron", "Patron"), ("shrine", "Shrine"), ("t3_watcher", "Base guardian"), ("core", "Patron core"))},
    "boss_tier_01_brazier_guardian": "Guardian", "boss_tier_02_sun_walker": "Walker", "t2_bull": "Walker, bull version", "midboss": "Mid Boss",
    "trooper_zipline_container": "Trooper zipline box", "neutral_gargoyle": "Gargoyle",
}


def thing(model: str, group: str = "") -> dict[str, Any]:
    stem = model.rsplit("/", 1)[1].removesuffix(".vmdl_c")
    name = _THINGS.get(stem) or re.sub(r"[_\s]+", " ", re.sub(r"^neutral_|_model(?=_|$)|_01$", "", stem)).strip() or stem
    return {"id": model, "name": name[:1].upper() + name[1:], "model": model, "folder": model.rsplit("/", 1)[0], "images": [], "object": True, "group": group}


def refs_in(d: bytes) -> list[str]:
    """Every file a compiled resource points to, from its RERL block."""
    first, blocks = struct.unpack_from("<II", d, 8)
    for i in range(blocks):
        at = 8 + first + i * 12
        if d[at:at + 4] == b"RERL":
            base = at + 4 + struct.unpack_from("<I", d, at + 4)[0]
            off, count = struct.unpack_from("<II", d, base)
            out = set()
            for k in range(count):
                p = base + off + k * 16 + 8
                p += struct.unpack_from("<q", d, p)[0]
                out.add(d[p:d.index(b"\0", p)].decode("utf-8", "replace"))
            return sorted(out)
    return []


class Game:
    """Read-only view of the installed game's main pak."""

    def __init__(self, manifest: dict[str, Any] | None = None) -> None:
        paths = (manifest or pipe.load_manifest())["paths"]
        self.dir = Path(paths["deadlock_citadel_dir"])
        self.csdk = Path(paths["csdk_root_dir"])
        self.blender = paths.get("blender_exe", "")
        self.pak = self.dir / "pak01_dir.vpk"
        if not self.pak.exists():
            raise ModError(f"Deadlock was not found in {self.dir}.\nSet the right folder in Settings (…\\Deadlock\\game\\citadel).")
        st = self.pak.stat()
        self.stamp = f"{st.st_size:x}_{int(st.st_mtime):x}"
        self.cache = CACHE / self.stamp
        self.cache.mkdir(parents=True, exist_ok=True)
        self.offset, self.files = load_cached(self.cache / "index.pkl", lambda: extract_abrams_skel.read_vpk_index(self.pak))
        self._heroes: list[dict[str, Any]] | None = None
        self._objects: list[dict[str, Any]] | None = None
        self._obj_groups: dict[str, list[tuple[str, str, list[tuple[str, str, str]]]]] = {}
        self._forms: list[dict[str, Any]] | None = None
        self._users: dict[str, dict[str, set[str]]] | None = None
        self._sounds: sound_catalog.Catalog | None = None

    def version(self) -> str:
        """The number Valve raises with every update, "" when it can't be read."""
        try:
            m = re.search(r"^ClientVersion=(\d+)", (self.dir / "steam.inf").read_text(errors="replace"), re.M)
        except OSError:
            return ""
        return m[1] if m else ""

    def changed(self) -> bool:
        """True when Steam updated the game after this list of files was read."""
        try:
            st = self.pak.stat()
        except OSError:
            return True
        return self.stamp != f"{st.st_size:x}_{int(st.st_mtime):x}"

    def read(self, rel: str) -> bytes:
        if rel not in self.files:
            raise ModError(f"This Deadlock version has no file named {rel}. It may have been renamed in an update.")
        return extract_abrams_skel.extract_vpk_entry(self.dir, self.offset, self.files[rel])

    def loose(self, rel: str) -> Path:
        """The compiled file on disk; the decompiler starts much faster on it than on the whole pak."""
        p = self.cache / "raw" / rel
        if p.exists():
            cache_care.touch(p)
        else:
            save_bytes(p, self.read(rel))
        return p

    def _cli(self, *args: str) -> str:
        from tools import extract_game_model
        exe = extract_game_model.ensure_vrf_cli(log_cb=lambda _s: None)
        r = subprocess.run([str(exe), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW, cwd=self.cache)
        return r.stdout + r.stderr

    def decompile(self, rel: str) -> Path:
        """Folder with the source files of one compiled resource, laid out by game path."""
        out = self.cache / "src" / unpacked(rel)
        if (out / ".done").exists():
            cache_care.touch(out / ".done")
            return out
        tmp = out.with_name(f"{out.name[:12]}.{os.getpid()}.{threading.get_ident()}")
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        try:
            if not rel.endswith((".vmat_c", ".vtex_c")):
                log = self._cli("-i", str(self.pak), "-f", rel, "-o", str(tmp) + "/", "-d", "--game", str(self.dir), "-q")
            else:
                log = self._cli("-i", str(self.loose(rel)), "-o", str(tmp) + "/", "-d", "--game", str(self.dir), "-q")
                want, got = tmp / rel[:-2], tmp / Path(rel[:-2]).name
                if got.exists() and got != want:
                    want.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(got, want)
            if not any(p.is_file() for p in tmp.rglob("*")):
                raise ModError(compile_words.not_unpacked(Path(rel).name, log))
            (tmp / ".done").write_text("")
            if not (out / ".done").exists():
                shutil.rmtree(out, ignore_errors=True)
                try:
                    move_into_place(tmp, out)
                except OSError:
                    if not (out / ".done").exists():
                        raise
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return out

    def decompile_file(self, file: Path, want: str = "*.vnmclip") -> Path:
        """Folder with the source of a compiled animation, or something else, out of a mod."""
        out = self.cache / "src_mods" / hashlib.sha1(file.read_bytes()).hexdigest()[:16]
        if (out / ".done").exists():
            cache_care.touch(out / ".done")
        else:
            tmp = out.with_name(f"{out.name}.{os.getpid()}.{threading.get_ident()}")
            shutil.rmtree(tmp, ignore_errors=True)
            tmp.mkdir(parents=True)
            try:
                log = self._cli("-i", str(file.resolve()), "-o", str(tmp.resolve()) + "/", "-d", "--game", str(self.dir), "-q")
                if not any(tmp.rglob(want)):
                    raise ModError(compile_words.not_unpacked(file.name, log))
                (tmp / ".done").write_text("")
                try:
                    move_into_place(tmp, out)
                except OSError:
                    if not (out / ".done").exists():
                        raise
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
        return out

    def references(self, rel: str) -> list[str]:
        """Every file a compiled resource points to."""
        return refs_in(self.read(rel))

    def texture_info(self, rel: str) -> dict[str, Any]:
        import vrf_icons
        try:
            if info := vrf_icons.read_vtex_header(self.read(rel)):
                if info["w"] > 0 and info["h"] > 0:
                    return {"w": info["w"], "h": info["h"], "mips": info["mips"], "format": info["format"]}
        except Exception:
            pass
        txt = self._cli("-i", str(self.loose(rel)), "-b", "DATA")
        num = lambda k: int(m[1]) if (m := re.search(rf"{k}\s*=\s*(\d+)", txt)) else 0  # noqa: E731
        fmt = re.search(r"VTEX_FORMAT_(\w+)", txt)
        return {"w": num("Width"), "h": num("Height"), "mips": num("NumMipLevels"), "format": fmt[1] if fmt else "BC7"}

    def texture_png(self, rel: str) -> Path:
        import vrf_icons
        out = self.cache / "png" / f"{slug(rel)}.png"
        if out.exists():
            cache_care.touch(out)
        else:
            out.parent.mkdir(parents=True, exist_ok=True)
            try:
                if im := vrf_icons.decode_vtex(self.read(rel)):
                    tmp_png = out.with_name(f"{out.stem}.{os.getpid()}.{threading.get_ident()}.tmp.png")
                    im.save(tmp_png, "PNG")
                    os.replace(tmp_png, out)
                    return out
            except Exception:
                pass
            tmp = out.parent / slug(rel)
            self._cli("-i", str(self.loose(rel)), "-o", str(tmp) + "/", "-d", "-q")
            made = sorted(tmp.rglob("*.*")) if tmp.exists() else []
            got = next((f for f in made if f.suffix == ".png"), None)
            if sum(f.suffix == ".png" for f in made) > 1 or any(f.suffix == ".mks" for f in made):
                shutil.rmtree(tmp, ignore_errors=True)
                raise ModError(f"{Path(rel).name.split('.')[0]} is an animated effect picture with several frames. Those can't be changed yet.")
            if got is None:
                raise ModError(f"Could not read the picture {rel}.")
            shutil.move(got, out)
            shutil.rmtree(tmp, ignore_errors=True)
        return out

    def skeleton(self, vnmskel: str) -> list[dict[str, Any]]:
        return load_cached(self.cache / "skel" / f"{slug(vnmskel)}.pkl", lambda: parse_skeleton(self, self.loose(vnmskel)))


    def heroes(self) -> list[dict[str, Any]]:
        """Playable heroes: internal name, display name, model, model folder, UI pictures."""
        if self._heroes is None:
            def find() -> list[dict[str, Any]]:
                pipe._apply_path_overrides(pipe.load_manifest())
                body = self._cli("-i", str(self.loose("scripts/heroes.vdata_c")), "-b", "DATA")
                names: dict[str, str] = {}
                for f in (self.dir / "resource/localization/citadel_gc_hero_names").glob("*english*"):
                    names.update(re.findall(r'"(hero_\w+?)(?::n)?"\s+"([^"]+)"', f.read_text(encoding="utf-8", errors="replace")))
                heads = [*re.finditer(r"(?m)^\t(hero_\w+)\s*=\s*$", body)]
                out = []
                for m, nxt in zip(heads, [*heads[1:], None]):
                    blk = body[m.end():nxt.start() if nxt else len(body)]
                    model = re.search(r'm_strModelName = resource_name:"([^"]+)"', blk)
                    state = re.search(r'm_eHeroDevelopmentState = "(\w+)"', blk)
                    out_now = state[1] == "EHeroDevState_Release" if state else "m_bInDevelopment = true" not in blk
                    if m[1] == "hero_base" or not model or not out_now or "m_bDisabled = true" in blk:
                        continue
                    rel = model[1] + "_c"
                    if rel not in self.files or m[1] not in names:
                        continue
                    pics = sorted({p.replace("{images}", "panorama/images").rsplit(".", 1)[0] + "_" + p.rsplit(".", 1)[1] + ".vtex_c"
                                   for p in re.findall(r'panorama:"file://(\{images\}/heroes/[^"]+\.\w+)"', blk)})
                    out.append({"id": m[1], "name": names[m[1]], "model": rel, "folder": rel.rsplit("/", 1)[0],
                                "images": [p for p in pics if p in self.files]})
                    if not any("_card_" in p for p in out[-1]["images"]):
                        out.pop()
                return sorted(out, key=lambda h: h["name"].lower())
            self._heroes = load_cached(self.cache / "heroes2.pkl", find)
        return self._heroes

    def hero(self, key: str) -> dict[str, Any]:
        """A hero, or anything else that has a model: its id is the model's path."""
        for h in [*self.heroes(), *self.forms()]:
            if key in (h["id"], h["name"], h["model"]):
                return h
        if key.endswith(".vmdl_c") and key in self.files:
            return next((o for o in self.objects() if o["id"] == key), None) or thing(key)
        raise ModError(f"No hero called {key}.")

    def forms(self) -> list[dict[str, Any]]:
        """Second bodies of heroes (Silver as a werewolf, Calico as a cat): models with their own skeleton that an ability puts in the"""
        if self._forms is None:
            def find() -> list[dict[str, Any]]:
                blocks = lambda f: {m[1]: m[2] for m in re.finditer(r"(?ms)^\t(\w+) = *\n(.*?)(?=^\t\w+ =|\Z)", self._cli("-i", str(self.loose(f)), "-b", "DATA"))}  # noqa: E731
                heroes, abilities, out = blocks("scripts/heroes.vdata_c"), blocks("scripts/abilities.vdata_c"), []
                for h in self.heroes():
                    for a in dict.fromkeys(re.findall(r'"(\w+)"', heroes.get(h["id"], ""))):
                        text = abilities.get(a, "")

                        for m in re.finditer(r'm_(?!Cursed)\w*Model\w* = *\s*\{[^{}]*?m_ModelName = resource_name:"([^"]+)"', text):
                            rel = m[1] + "_c"
                            if rel not in self.files or rel == h["model"] or any(o["model"] == rel for o in out):
                                continue
                            kind = (re.findall(r'_my_subclass_name = "(?:modifier_)?(\w+)"', text[:m.start()]) or [Path(m[1]).stem])[-1]
                            kind = re.sub(r"(?<=\w)form$", " form", kind).replace("_", " ")
                            out.append({"id": rel, "name": f"{h['name']}, {kind}", "model": rel, "folder": rel.rsplit("/", 1)[0], "images": h["images"], "of": h["id"]})
                return out
            self._forms = load_cached(self.cache / "forms2.pkl", find)
        return self._forms

    def playable(self) -> list[dict[str, Any]]:
        """All heroes, each followed by its other forms."""
        return [x for h in self.heroes() for x in (h, *(f for f in self.forms() if f["of"] == h["id"]))]

    def main_form(self, hero: dict[str, Any]) -> dict[str, Any]:
        """The hero whose other form this is, else the entry itself. Abilities, effects and sounds belong to them."""
        return self.hero(hero["of"]) if hero.get("of") else hero

    def clip_owner(self, clip: str, hero_id: str) -> str:
        """Whose list this animation is in: this hero's, or that of another form, a helper or a turret, to which older mods did not tell it apart. "" for nobody's."""
        try:
            first = [self.hero(hero_id)]
        except ModError:
            first = []
        near = [f for f in self.forms() if f["of"] == hero_id] + [o for o in self.objects() if clip.startswith(o["folder"] + "/")]
        return next((h["id"] for h in [*first, *near] if clip in self.clips(h)), "")

    def objects(self) -> list[dict[str, Any]]:
        """Everything with a model that is not a hero, as entries like those of `heroes`, with the "group" it belongs to."""
        if self._objects is None:
            def find() -> list[dict[str, Any]]:
                models = {f for f in self.files if f.endswith(".vmdl_c") and f.startswith("models/")}
                whole = {f for f in models if f.rsplit("/", 1)[0] + ".vmdl_c" not in models and not re.search(r"gib|piece_?\d|debris|_lod\d|collision|_phys\b", f)}
                named = lambda f: {m.lower() + "_c" for m in re.findall(r'"([^"]+\.vmdl)"', next(self.decompile(f).rglob("*.vdata")).read_text(encoding="utf-8", errors="replace"))} & models  # noqa: E731
                group = dict.fromkeys(whole, "Map and scenery")
                for g, start in (("Abilities and weapons", ("models/abilities/", "models/weapons/", "models/particle/")), ("Hideout", ("models/hideout/",)),
                                 ("Pickups and objects", ("models/items/", "models/props_gameplay/", "models/shop/", "models/halloween/"))):
                    group.update({f: g for f in whole if f.startswith(start)})
                group.update(dict.fromkeys(named("scripts/abilities.vdata_c"), "Abilities and weapons"))
                group.update(dict.fromkeys(named("scripts/npc_units.vdata_c"), "Troopers and creatures"))
                heroes = {h["model"] for h in self.playable()}
                out = [thing(f, g) for f, g in group.items() if f not in heroes and not f.startswith(("models/dev/", "models/test/", "models/editor/"))
                       and not (f.startswith("models/heroes") and g == "Map and scenery")]
                count: dict[tuple[str, str], int] = {}
                for o in sorted(out, key=lambda o: o["id"]):
                    k = (o["group"], o["name"])
                    count[k] = count.get(k, 0) + 1
                    if count[k] > 1:
                        o["name"] += f" {count[k]}"
                return sorted(out, key=lambda o: [int(w) if w.isdigit() else w for w in re.split(r"(\d+)", "a" + o["name"].lower())])
            self._objects = load_cached(self.cache / "objects3.pkl", find)
        return self._objects

    def categorized_objects(self, kind: str) -> list[tuple[str, str, list[tuple[str, str, str]]]]:
        """Group `Abilities and weapons` or `Troopers and creatures` by hero or logical category."""
        if kind in self._obj_groups:
            return self._obj_groups[kind]

        objs = [o for o in self.objects() if o["group"] == kind]
        heroes = self.heroes()
        alias_to_hero: dict[str, dict[str, Any]] = {}
        by_id = {h["id"]: h for h in heroes}
        for h in heroes:
            slug_id = h["id"].removeprefix("hero_").lower()
            folder_stem = h["folder"].rstrip("/").split("/")[-1].lower().removesuffix("_v2")
            for tok in {slug_id, folder_stem, h["name"].lower().replace(" ", "_"), h["name"].lower().replace(" ", "")}:
                if tok and len(tok) >= 3:
                    alias_to_hero[tok] = h
        extra_aliases = {
            "artist": "hero_artist", "astro": "hero_astro", "atlas": "hero_atlas", "bookworm": "hero_bookworm",
            "chessmaster": "hero_chessmaster", "chrono": "hero_chrono", "deadpack": "hero_deadpack",
            "digger": "hero_krill", "krill": "hero_krill", "doorman": "hero_doorman", "familiar": "hero_familiar",
            "fencer": "hero_fencer", "forge": "hero_forge", "engineer": "hero_forge", "mcginnis": "hero_forge",
            "frank": "hero_frank", "ghost": "hero_ghost", "geist": "hero_ghost", "gigawatt": "hero_gigawatt",
            "hornet": "hero_hornet", "vindicta": "hero_hornet", "inferno": "hero_inferno", "infernus": "hero_inferno",
            "magician": "hero_magician", "sinclair": "hero_magician", "nano": "hero_nano", "calico": "hero_nano",
            "necro": "hero_necro", "graves": "hero_necro", "nurse": "hero_nurse", "orion": "hero_orion",
            "archer": "hero_orion", "grey_talon": "hero_orion", "pocket": "hero_synth", "synth": "hero_synth",
            "priest": "hero_priest", "venator": "hero_priest", "punkgoat": "hero_punkgoat", "billy": "hero_punkgoat",
            "tengu": "hero_tengu", "ivy": "hero_tengu", "unicorn": "hero_unicorn", "celeste": "hero_unicorn",
            "vampirebat": "hero_vampirebat", "mina": "hero_vampirebat", "viper": "hero_viper", "vyper": "hero_viper",
            "werewolf": "hero_werewolf", "silver": "hero_werewolf",
        }
        for tok, hid in extra_aliases.items():
            if hid in by_id:
                alias_to_hero[tok] = by_id[hid]

        def _match_hero(o: dict[str, Any], model_to_hero: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
            mpath = o["model"].lower()
            if hobj := model_to_hero.get(mpath):
                return hobj
            if mpath.startswith("models/heroes"):
                segs = mpath.split("/")
                if len(segs) >= 3 and segs[2] in alias_to_hero:
                    return alias_to_hero[segs[2]]
            fname = mpath.rsplit("/", 1)[-1].removesuffix(".vmdl_c")
            fparts = fname.split("_")
            for cand in (fparts[0], "_".join(fparts[:2])):
                if cand in alias_to_hero:
                    return alias_to_hero[cand]
            for prefix, hid in (
                ("ice_dome", "hero_kelvin"), ("ice_path", "hero_kelvin"),
                ("healing_canister", "hero_forge"), ("portal_slime", "hero_viscous"),
                ("tengu_", "hero_tengu"), ("cat_statue", "hero_nano"),
            ):
                if fname.startswith(prefix) and hid in by_id:
                    return by_id[hid]
            if fname == "bat" and "hero_vampirebat" in by_id:
                return by_id["hero_vampirebat"]
            for tok in fparts:
                if tok in alias_to_hero and len(tok) >= 4:
                    return alias_to_hero[tok]
            return None

        if kind == "Abilities and weapons":
            model_to_hero: dict[str, dict[str, Any]] = {}
            try:
                h_txt = self._cli("-i", str(self.loose("scripts/heroes.vdata_c")), "-b", "DATA")
                ab_txt = self._cli("-i", str(self.loose("scripts/abilities.vdata_c")), "-b", "DATA")
                ab_to_hero: dict[str, dict[str, Any]] = {}
                heads = [*re.finditer(r"(?m)^\t(hero_[a-z0-9_]+)\s*=", h_txt)]
                for m, nxt in zip(heads, [*heads[1:], None]):
                    hobj = by_id.get(m[1])
                    if not hobj:
                        continue
                    blk = h_txt[m.end():nxt.start() if nxt else len(h_txt)]
                    for ab in re.findall(r'"((?:citadel_ability_|ability_)[a-z0-9_]+)"', blk, re.I):
                        ab_to_hero[ab.lower()] = hobj
                ab_heads = [*re.finditer(r"(?m)^\t([A-Za-z0-9_]+)\s*=", ab_txt)]
                for m, nxt in zip(ab_heads, [*ab_heads[1:], None]):
                    hobj = ab_to_hero.get(m[1].lower())
                    if not hobj:
                        continue
                    blk = ab_txt[m.end():nxt.start() if nxt else len(ab_txt)]
                    for mp_m in re.findall(r'"([^"]+\.vmdl)"', blk, re.I):
                        model_to_hero[mp_m.lower() + "_c"] = hobj
            except Exception:
                pass

            wip_prefixes = (
                "butcher", "cadence", "druid", "fathom", "kali", "operative", "shieldguy", "sumo",
                "cowboy", "slork", "trapper", "wrecker", "boho", "swan", "rutger", "thumper",
                "tokamak", "vandal", "yakuza", "gunslinger", "ferro", "general", "skele",
            )
            shared_kw = (
                "magic_carpet", "phantom_strike", "riot_shield", "armor_suppressor", "faraday_cage",
                "defensive_fortress", "quarantine", "skyduel", "bounce_pad", "soul_container",
                "portal_fx", "grenade", "bullet",
            )
            buckets: dict[str, tuple[str, list[tuple[str, str, str]]]] = {}
            strip_tokens = sorted(set(alias_to_hero), key=len, reverse=True)

            for o in objs:
                mpath = o["model"].lower()
                name = o["name"]
                lname = name.lower()
                fname = mpath.rsplit("/", 1)[-1].removesuffix(".vmdl_c")
                if any(k in mpath or k in lname for k in ("christmas", "xmas", "halloween")):
                    gk, gt, label = "cat:holiday", "Holiday & Events", name
                elif hobj := _match_hero(o, model_to_hero):
                    gk, gt = hobj["id"], hobj["name"]
                    label = name
                    for tok in strip_tokens:
                        t_sp = tok.replace("_", " ")
                        if lname.startswith(t_sp + " "):
                            rest = name[len(t_sp) + 1:].strip()
                            if len(rest) >= 2:
                                label = rest[0].upper() + rest[1:]
                            break
                elif mpath.startswith("models/heroes") or fname.split("_")[0] in wip_prefixes or fname == "octopus":
                    gk, gt, label = "cat:wip", "Unreleased / WIP Heroes", name
                elif any(k in mpath or k in fname for k in ("patron", "shrine", "effigy", "sinners_sacrifice", "tier2_boss", "koth_")):
                    gk, gt, label = "cat:bosses", "Objectives & Bosses", name
                elif mpath.startswith(("models/weapons/", "models/w_models/", "models/props_gameplay/")) or any(k in fname for k in shared_kw):
                    gk, gt, label = "cat:shared", "Shared Items & Weapons", name
                else:
                    gk, gt, label = "cat:fx", "Generic & Particle FX", name
                blob = f"{gt} {name} {o['id']} {o['model']}".lower()
                buckets.setdefault(gk, (gt, []))[1].append((o["id"], label, blob))

            hero_groups = sorted(
                ((gk, gt, sorted(rows, key=lambda r: r[1].lower())) for gk, (gt, rows) in buckets.items() if gk.startswith("hero_")),
                key=lambda g: g[1].lower(),
            )
            tail_order = ("cat:wip", "cat:shared", "cat:bosses", "cat:holiday", "cat:fx")
            tail_groups = [
                (gk, buckets[gk][0], sorted(buckets[gk][1], key=lambda r: r[1].lower()))
                for gk in tail_order if gk in buckets
            ]
            out = [*hero_groups, *tail_groups]

        elif kind == "Troopers and creatures":
            buckets_tc: dict[str, tuple[str, list[tuple[str, str, str]]]] = {}
            for o in objs:
                mpath = o["model"].lower()
                name = o["name"]
                fname = mpath.rsplit("/", 1)[-1].removesuffix(".vmdl_c")
                hobj = _match_hero(o, {})
                if hobj or mpath.startswith(("models/heroes", "models/abilities/")) or fname.startswith(("cowboy_", "rabbit", "strangling_gloom")):
                    gk, gt = "cat:summons", "Hero Summons & Forms"
                    label = f"{hobj['name']} — {name}" if hobj and hobj["name"].lower() not in name.lower() else name
                elif any(k in fname for k in ("trooper", "medic")):
                    gk, gt, label = "cat:troopers", "Troopers", name
                elif any(k in fname for k in ("guardian", "walker", "patron", "shrine", "effigy", "midboss", "sinners_sacrifice", "watcher_amber", "watcher_sapphire")):
                    gk, gt, label = "cat:bosses", "Objectives & Bosses", name
                else:
                    gk, gt, label = "cat:neutrals", "Neutral Creeps & Critters", name
                blob = f"{gt} {label} {name} {o['id']} {o['model']}".lower()
                buckets_tc.setdefault(gk, (gt, []))[1].append((o["id"], label, blob))
            tc_order = ("cat:summons", "cat:troopers", "cat:bosses", "cat:neutrals")
            out = [
                (gk, buckets_tc[gk][0], sorted(buckets_tc[gk][1], key=lambda r: r[1].lower()))
                for gk in tc_order if gk in buckets_tc
            ]

        elif kind == "Pickups and objects":
            buckets_po: dict[str, tuple[str, list[tuple[str, str, str]]]] = {}
            for o in objs:
                mpath = o["model"].lower()
                name = o["name"]
                lname = name.lower()
                if any(k in mpath or k in lname for k in ("halloween", "xmas", "christmas", "giftbox")):
                    gk, gt = "cat:holiday", "Holiday & Events"
                elif any(k in mpath or k in lname for k in ("powerup", "rejuv", "ult_pickup", "idol", "urn", "cursed_apple", "coin")):
                    gk, gt = "cat:powerups", "Powerups & Pickups"
                elif any(k in mpath or k in lname for k in ("/shop/", "shop_", "open_sign", "gun_shop")):
                    gk, gt = "cat:shops", "Shops & Signs"
                elif any(k in mpath or k in lname for k in ("crate", "item_container", "jar_", "vase", "barrel", "lion_statue", "piano", "treble_clef", "vault")):
                    gk, gt = "cat:breakables", "Crates, Vaults & Breakables"
                elif any(k in mpath or k in lname for k in ("zipline", "zip_tower", "payload", "portal", "hatch", "bridge_troll", "br_wall", "generator", "ammo_stand", "trap", "mine", "trigger", "base_core", "ice_path")):
                    gk, gt = "cat:mechanics", "Ziplines & Map Mechanics"
                else:
                    gk, gt = "cat:other", "Other Objects"
                blob = f"{gt} {name} {o['id']} {o['model']}".lower()
                buckets_po.setdefault(gk, (gt, []))[1].append((o["id"], name, blob))
            po_order = ("cat:powerups", "cat:breakables", "cat:mechanics", "cat:shops", "cat:holiday", "cat:other")
            out = [
                (gk, buckets_po[gk][0], sorted(buckets_po[gk][1], key=lambda r: r[1].lower()))
                for gk in po_order if gk in buckets_po
            ]

        elif kind == "Hideout":
            buckets_hi: dict[str, tuple[str, list[tuple[str, str, str]]]] = {}
            for o in objs:
                mpath = o["model"].lower()
                name = o["name"]
                lname = name.lower()
                fname = mpath.rsplit("/", 1)[-1].removesuffix(".vmdl_c")
                label = name
                if lname.startswith("hideout "):
                    rest = name[8:].strip()
                    if len(rest) >= 2:
                        label = rest[0].upper() + rest[1:]
                if any(k in fname or k in lname for k in ("ranked", "rank_", "trophy", "voted")):
                    gk, gt = "cat:ranked", "Ranked Plaques & Trophies"
                elif any(k in fname or k in lname for k in ("winter", "xmas", "christmas", "jackfrost")):
                    gk, gt = "cat:winter", "Winter & Holiday"
                elif any(k in fname or k in lname for k in ("bar_", "bartender", "cozy", "fireplace", "furniture", "rug", "chair", "bookshelf", "bookstack", "drapes", "curtain", "wardrobe", "wallframe", "dartboard", "drafting", "workbench")):
                    gk, gt = "cat:bar", "Bar & Lounge"
                elif any(k in fname or k in lname for k in ("fortune", "ghost", "ritual", "salt_circle", "candle", "sconce", "mortar", "mousetrap")):
                    gk, gt = "cat:occult", "Fortune Teller & Occult"
                elif any(k in fname or k in lname for k in ("button", "news_computer", "sandbox", "tickermachine", "gramophone", "item_", "deadlock", "logo")):
                    gk, gt = "cat:controls", "Controls & Interactive"
                elif any(k in fname or k in lname for k in ("blockout", "archway", "window", "glass", "stair", "wood_", "chimney", "train_")):
                    gk, gt = "cat:arch", "Rooms & Architecture"
                else:
                    gk, gt = "cat:other", "Other Hideout Props"
                blob = f"{gt} {name} {o['id']} {o['model']}".lower()
                buckets_hi.setdefault(gk, (gt, []))[1].append((o["id"], label, blob))
            hi_order = ("cat:bar", "cat:occult", "cat:controls", "cat:ranked", "cat:arch", "cat:winter", "cat:other")
            out = [
                (gk, buckets_hi[gk][0], sorted(buckets_hi[gk][1], key=lambda r: r[1].lower()))
                for gk in hi_order if gk in buckets_hi
            ]

        elif kind == "Map and scenery":
            buckets_ms: dict[str, tuple[str, list[tuple[str, str, str]]]] = {}
            for o in objs:
                mpath = o["model"].lower()
                name = o["name"]
                segs = mpath.removeprefix("models/").split("/")
                top = segs[0]
                sub = segs[1] if len(segs) > 2 else ""
                if top == "architecture" and any(k in sub for k in ("apartment", "appartment", "hotel", "parc")):
                    gk, gt = "cat:arch_res", "Architecture — Apartments & Hotels"
                elif top == "architecture" and any(k in sub for k in ("gov", "church", "theatre", "theater", "campus", "asylum", "midas", "museum", "library", "courthouse", "bank")):
                    gk, gt = "cat:arch_civic", "Architecture — Civic & Landmarks"
                elif top == "architecture" and any(k in sub for k in ("factory", "storefront", "chinatown", "danas", "alley", "scaffolding", "subway", "shop", "market", "diner", "broadway", "industrial")):
                    gk, gt = "cat:arch_comm", "Architecture — Commercial & Subway"
                elif top in ("architecture", "window_indus_01", "buildings"):
                    gk, gt = "cat:arch_other", "Architecture — Structural & Trim"
                elif top in ("props_endgame", "base"):
                    gk, gt = "cat:bases", "Bases & Endgame"
                elif top in ("props_street", "street", "props_city", "props_signage", "billboard", "props_lamps", "props_lanterns", "candles", "props_barricades", "barricades", "overlays"):
                    gk, gt = "cat:streets", "Streets, Signs & Lighting"
                elif top in ("diner", "broadway", "props_broadway", "wallstreet", "waterfront", "props_market", "props_pharmacy", "props_slum", "conservatory", "gym", "props_cemetery", "furniture", "props_table"):
                    gk, gt = "cat:districts", "Districts & Interiors"
                elif top in ("factory", "props_industrial", "pipes", "props_catwalks", "catwalks", "railings", "rooftop", "props_ladders", "props_retainingwalls", "props_structures", "survivor_tech"):
                    gk, gt = "cat:industrial", "Industrial, Pipes & Catwalks"
                elif top in ("props_vehicles", "vehicles"):
                    gk, gt = "cat:vehicles", "Vehicles"
                elif top in ("foliage", "park", "props_nature", "rocks", "shroom"):
                    gk, gt = "cat:nature", "Nature & Parks"
                elif top == "props_statues":
                    gk, gt = "cat:statues", "Statues & Monuments"
                elif top in ("backdrop", "buildings_background", "clouds"):
                    gk, gt = "cat:backdrop", "Skyline & Backdrop"
                elif top in ("winter", "thanksgiving"):
                    gk, gt = "cat:seasonal", "Seasonal & Events"
                elif top in ("npc", "npc_units", "ui", "match_intro", "effects", "upgrades"):
                    gk, gt = "cat:npc_ui", "NPCs, UI & Match Intro"
                else:
                    gk, gt = "cat:props", "Props & Clutter"
                blob = f"{gt} {name} {o['id']} {o['model']}".lower()
                buckets_ms.setdefault(gk, (gt, []))[1].append((o["id"], name, blob))
            ms_order = (
                "cat:arch_res", "cat:arch_civic", "cat:arch_comm", "cat:arch_other",
                "cat:bases", "cat:streets", "cat:districts", "cat:industrial",
                "cat:vehicles", "cat:nature", "cat:statues", "cat:backdrop",
                "cat:seasonal", "cat:npc_ui", "cat:props",
            )
            out = [
                (gk, buckets_ms[gk][0], sorted(buckets_ms[gk][1], key=lambda r: r[1].lower()))
                for gk in ms_order if gk in buckets_ms
            ]
        else:
            out = [("cat:all", kind, [(o["id"], o["name"], f"{o['name']} {o['id']}".lower()) for o in objs])]

        self._obj_groups[kind] = out
        return out

    def materials(self, model: str) -> list[str]:
        return [r + "_c" for r in self.references(model) if r.endswith(".vmat") and r + "_c" in self.files]

    def folder_files(self, folder: str, ext: str) -> list[str]:
        return sorted(f for f in self.files if f.startswith(folder + "/") and f.endswith(ext))

    def clips(self, hero: dict[str, Any]) -> list[str]:
        """The animations this hero's animation graphs play, wherever they are stored. Folders and graphs also hold those of helpers and"""
        bones = lambda f: {r for r in self.references(f) if r.endswith(".vnmskel")}  # noqa: E731
        def find() -> list[str]:
            todo, seen, found = [hero["model"]], set(), set()
            while todo:
                f = todo.pop()
                if f in seen or f not in self.files:
                    continue
                seen.add(f)
                for r in self.references(f):
                    if ".vnmclip" in r:
                        found.add(r.split("+")[0] + "_c")
                    elif ".vnmgraph" in r:
                        todo.append(r + "_c")
            if not hero.get("object"):
                found |= {f for f in self.folder_files(hero["folder"], ".vnmclip_c") if "+" not in f}
            own = bones(hero["model"])
            return sorted(f for f in found if f in self.files and (not own or own & bones(f)))
        return load_cached(self.cache / "clips2" / f"{slug(hero['id'])}.pkl", find)

    def material_textures(self, material: str) -> dict[str, str]:
        """Shader input -> compiled texture, e.g. g_tColor -> models/.../abrams_coat_color_png_x.vtex_c."""
        def find() -> dict[str, str]:
            txt = self._cli("-i", str(self.loose(material)), "-b", "DATA")
            return {k: v + "_c" for k, v in re.findall(r'm_name = "([^"]+)"\s*m_pValue = resource(?:_name)?:"([^"]+)"', txt)}
        return load_cached(self.cache / "mat" / f"{slug(material)}.pkl", find)

    def users(self) -> dict[str, dict[str, set[str]]]:
        """Who uses what: {"heroes": material or animation -> names of heroes and objects, "materials": texture -> materials}."""
        if self._users is None:
            def find() -> dict[str, dict[str, set[str]]]:
                heroes: dict[str, set[str]] = {}
                mats: dict[str, set[str]] = {}
                for h in [*self.playable(), *self.objects()]:
                    for f in [*self.materials(h["model"]), *(self.clips(h) if h.get("group") != "Map and scenery" else [])]:
                        heroes.setdefault(f, set()).add(h["name"])
                for f in self.files:
                    if f.endswith(".vmat_c"):
                        for t in self.references(f):
                            mats.setdefault(t + "_c", set()).add(f)
                return {"heroes": heroes, "materials": mats}
            self._users = load_cached(self.cache / "users4.pkl", find)
        return self._users

    def also_used_by(self, rel: str, hero: str = "") -> list[str]:
        """Other heroes and objects that change too when this material or animation is replaced."""
        return sorted(self.users()["heroes"].get(rel, set()) - {hero})

    def sounds(self) -> sound_catalog.Catalog:
        if self._sounds is None:
            self._sounds = load_cached(self.cache / sound_catalog.list_name(self), lambda: sound_catalog.build(self))
        return self._sounds

    def sound_file(self, rel: str) -> Path:
        """The game's sound as a WAV or MP3."""
        f = next((p for p in self.decompile(rel).rglob("*") if p.suffix.lower() in (".wav", ".mp3")), None)
        if not f:
            raise ModError(f"{Path(rel).name} has no sound this editor can play.")
        return f

    def sound_loops(self, rel: str) -> bool:
        import vrf_sound
        try:
            if hdr := vrf_sound.read_vsnd_header(self.read(rel)):
                return bool(hdr["loops"])
        except Exception:
            pass
        m = re.search(r"LoopStart:\s*(-?\d+)", self._cli("-i", str(self.loose(rel)), "-b", "DATA"))
        return bool(m and int(m[1]) >= 0)

    def search(self, words: str, exts: tuple[str, ...], limit: int = 600) -> list[str]:
        parts = words.lower().split()
        out = []
        for f in self.files:
            if f.endswith(exts) and all(p in f for p in parts):
                out.append(f)
                if len(out) >= limit:
                    break
        return sorted(out)


def parse_skeleton(game: Game, file: Path) -> list[dict[str, Any]]:
    text = game._cli("-i", str(file.resolve()), "-b", "DATA")
    try:
        return extract_abrams_skel.parse_vnmskel_kv3(text)["bones"]
    except RuntimeError as exc:
        raise ModError(f"The skeleton {file.name} could not be read ({exc}).") from None
