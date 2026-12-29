"""Materials: their pictures and values, and how merged mods leave them."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import threading
from collections import ChainMap
from pathlib import Path
from typing import Any
import numpy as np
import build_mod
from tools import cache_care
import extract_abrams_skel
from kit_base import ModError, move_into_place, unpacked
from kit_game import Game
from kit_pictures import open_picture
from kit_projects import source_path
from kit_vpk import _mod_file


def read_vmat(path: Path) -> dict[str, str]:
    """The material's own settings. Its nested blocks (animated parameters, attributes) are kept whole under "{name}"."""
    text = path.read_text(encoding="utf-8", errors="replace").replace("\r", "")
    vals = dict(re.findall(r'^\t"([^"]+)"\s+"([^"]*)"\s*$', text, re.M))
    vals.update({"{" + m[1] + "}": m[0].strip("\n") for m in re.finditer(r'^\t"?([^"\s]+)"?[ \t]*\n\t\{\n.*?^\t\}[ \t]*$', text, re.M | re.S)})
    return vals


def write_vmat(path: Path, vals: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('"Layer0"\n{\n' + "".join(v + "\n" if k[0] == "{" else f'\t"{k}"\t"{v}"\n' for k, v in vals.items()) + "}\n", encoding="utf-8")


def material_source(game: Game, rel: str) -> tuple[Path, dict[str, str]]:
    src = game.decompile(rel)
    vmat = src / rel[:-2]
    if not vmat.exists():
        raise ModError(f"{rel} could not be opened as a material.")
    vals = read_vmat(vmat)
    if "{MaterialLayers}" in vals:
        vals = {k: v for k, v in vals.items() if k != "{MaterialLayers}" and not k.startswith("MaterialLayerReference")}
    return src, vals


def true_flat_values(game: Game, rel: str, vals: dict[str, str]) -> None:
    """The decompiler gets some one-colour masks wrong (a see-through shawl, no outline). Read them from the real textures."""
    tex = game.material_textures(rel)
    for key, source, channel in (("TextureTranslucency1", "g_tColor", 3), ("TextureNprOutlineMask1", "g_tNprOutlineMask", 0),
                                 ("TextureRimLightMask1", "g_tTintMaskRimLightMask", 1)):
        if vals.get(key, "").startswith("[") and tex.get(source) in game.files:
            a = np.asarray(open_picture(game.texture_png(tex[source])))[..., channel]
            if np.ptp(a) <= 2:
                v = f"{a.mean() / 255:.6f}"
                vals[key] = f"[{v} {v} {v} 0.0]"


class ModdedGame(Game):
    """The game with one material as merged mods leave it. A skin that is made on top of such a mod starts from here."""
    _locks: dict[Path, Any] = {}

    def __init__(self, game: Game, files: dict[str, bytes]) -> None:
        """`files`: the material and those of its pictures that the mods bring."""
        self.__dict__.update(game.__dict__)
        self.under = game
        self.cache = game.cache / "mod_clips" / f"skin_{hashlib.sha1(b''.join(k.encode() + files[k] for k in sorted(files))).hexdigest()[:16]}"
        self.cache.mkdir(parents=True, exist_ok=True)
        cache_care.touch_folder(self.cache)
        self.pack, self._own = self.cache / "pack.vpk", ModdedGame._locks.setdefault(self.cache, threading.RLock())
        with self._own:
            if not self.pack.exists():
                tmp = self.cache / f"{os.getpid()}.{threading.get_ident()}.tmp"
                build_mod.build_vpk_v2(files, tmp)
                try:
                    move_into_place(tmp, self.pack)
                except OSError:
                    tmp.unlink(missing_ok=True)
                    if not self.pack.exists():
                        raise
        self._at, self._inside = extract_abrams_skel.read_vpk_index(self.pack)
        self.files = ChainMap(self._inside, game.files)

    def read(self, rel: str) -> bytes:
        return _mod_file(self.pack, self._at, self._inside[rel]) if rel in self._inside else self.under.read(rel)

    def decompile(self, rel: str) -> Path:
        if rel not in self._inside:
            return self.under.decompile(rel)
        with self._own:
            out = self.cache / "src" / unpacked(rel)
            if not (out / ".done").exists():
                shutil.rmtree(out, ignore_errors=True)
                out.mkdir(parents=True)
                log = self._cli("-i", str(self.pack), "-f", rel, "-o", str(out) + "/", "-d", "--game", str(self.dir), "-q")
                if not (out / rel[:-2]).exists():
                    raise ModError(f"Could not read {Path(rel).name} from the mod you merged.\n{log[-600:]}")
                (out / ".done").write_text("")
            return out

    def texture_png(self, rel: str) -> Path:
        with self._own:
            return super().texture_png(rel) if rel in self._inside else self.under.texture_png(rel)

    def material_textures(self, material: str) -> dict[str, str]:
        with self._own:
            return super().material_textures(material) if material in self._inside else self.under.material_textures(material)

    def users(self) -> dict[str, dict[str, set[str]]]:
        return self.under.users()


_VIEWS: dict[tuple[Any, ...], Game] = {}
_VIEW_LOCK = threading.RLock()


def with_mods(game: Game, rel: str, mods: list[Any]) -> Game:
    """The game as merged mods leave this material: `game` itself when none of them touches it. `mods`: imported files, with their `moves` (see repair), a later one counts more."""
    rows = [m if isinstance(m, dict) else {"file": m} for m in mods]
    paths = [(p, m.get("moves") or {}) for m in rows if (p := source_path(m["file"])).is_file()]
    key = (str(game.cache), rel, *((str(p), (st := p.stat()).st_size, st.st_mtime_ns, *sorted(moves.items())) for p, moves in paths))
    if not paths:
        return game
    with _VIEW_LOCK:
        if key not in _VIEWS or not getattr(_VIEWS[key], "pack", game.pak).exists():
            while len(_VIEWS) > 200:
                _VIEWS.pop(next(iter(_VIEWS)))
            _VIEWS[key] = _modded(game, rel, paths)
        return _VIEWS[key]


def _modded(game: Game, rel: str, paths: list[tuple[Path, dict[str, str]]]) -> Game:
    have: dict[str, tuple[Path, int, Any]] = {}
    for p, moves in paths:
        try:
            offset, idx = extract_abrams_skel.read_vpk_index(p)
        except Exception:  # noqa: BLE001
            continue
        have.update({moves.get(k, k).lower(): (p, offset, v) for k, v in idx.items() if k.endswith((".vmat_c", ".vtex_c"))})
    bring = lambda r: _mod_file(*have[r])  # noqa: E731
    files = {rel: bring(rel) if rel in have else game.read(rel)}
    seen = type("One", (), {"read": lambda _s, r: files[r]})()
    files |= {t: bring(t) for r in Game.references(seen, rel) if (t := r + "_c") in have}
    return ModdedGame(game, files) if len(files) > 1 or rel in have else game


def colour_texture(game: Game, rel: str) -> str | None:
    """The compiled colour picture of a material, when only this material uses it. Replacing just that file keeps"""
    tex = game.material_textures(rel).get("g_tColor")
    if tex not in game.files or tex.startswith("materials/") or len(game.users()["materials"].get(tex, {rel}) - {rel}):
        return None
    return tex


def colour_picture(game: Game, rel: str) -> Path | None:
    """The picture that colour changes start from; the preview and the build use the same one."""
    tex = game.material_textures(rel).get("g_tColor")
    return game.texture_png(tex) if tex in game.files else None


def texture_slots(vals: dict[str, str]) -> dict[str, str]:
    """Material settings that hold a picture, e.g. TextureColor1 -> its PNG."""
    return {k: v for k, v in vals.items() if v.lower().endswith((".png", ".tga"))}


def color_slots(vals: dict[str, str]) -> list[str]:
    slots = texture_slots(vals)
    main = [k for k in slots if re.fullmatch(r"(Texture|g_t)(Base)?(Color|Albedo|Diffuse)[A-D]?\d?", k)]
    return main or [k for k in slots if "color" in k.lower() and not re.search(r"alt|mask|tint|trans|illum", k.lower())][:1]


SLOT_NAMES = {"Color": "Colour", "Normal": "Bumps", "Metalness": "Metal shine", "Roughness": "Roughness", "AmbientOcclusion": "Shadows (AO)",
              "SelfIllumMask": "Glow mask", "TintMask": "Tint mask", "AltColor": "Alternate colour", "Translucency": "Transparency"}


def slot_label(key: str) -> str:
    base = re.sub(r"^(Texture|g_t)|\d$", "", key)
    return SLOT_NAMES.get(base, re.sub(r"(?<=[a-z])(?=[A-Z])", " ", base))


def as_worn(game: Game, path: str, skin: dict[str, Any]) -> tuple[Game, dict[str, Any]]:
    """(the game with what merged mods make of a material, the changes on top of it)"""
    return with_mods(game, path, skin.get("mods") or []), skin
