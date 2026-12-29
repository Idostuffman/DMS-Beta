"""Universal Deadlock Asset Catalog & on-demand Source2Viewer-CLI GLB extractor."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path

from tools import places
from typing import Callable

from tools import cache_care, extract_game_model, extract_tf2_taunts

PROJECT_ROOT = places.HOME
ASSETS_CACHE_DIR = places.CACHE / "assets"

HERO_DISPLAY_NAMES: dict[str, str] = {
    "abrams": "Abrams",
    "atlas_detective_v2": "Abrams (Detective v2)",
    "archer": "Grey Talon (v1)",
    "archer_v2": "Grey Talon",
    "artist": "Artist",
    "astro": "Holliday (Astro)",
    "baba": "Baba",
    "bebop": "Bebop",
    "bookworm": "Bookworm",
    "butcher": "Butcher",
    "cadence": "Cadence",
    "chessmaster": "Chessmaster",
    "chrono": "Paradox",
    "deadpack": "Deadpack",
    "digger": "Mo & Krill",
    "doorman": "Doorman (v1)",
    "doorman_v2": "Doorman",
    "drifter": "Drifter",
    "druid": "Druid",
    "dynamo": "Dynamo",
    "engineer": "McGinnis (Staging)",
    "familiar": "Familiar",
    "fencer": "Fencer",
    "frank": "Frank",
    "geist": "Lady Geist",
    "gen_man": "Gen Man",
    "ghost": "Lady Geist (Staging)",
    "gigawatt_prisoner": "Seven",
    "grey_talon": "Grey Talon (Owl)",
    "haze": "Haze",
    "hornet_v3": "Vindicta",
    "inferno": "Infernus (v1)",
    "inferno_v4": "Infernus",
    "ivy": "Ivy",
    "tengu": "Ivy (Tengu)",
    "kelvin": "Kelvin (v1)",
    "kelvin_v2": "Kelvin",
    "lash": "Lash",
    "magician": "Sinclair (v1)",
    "magician_v2": "Sinclair (Magician)",
    "mcginnis": "McGinnis",
    "mirage": "Mirage (v1)",
    "mirage_v2": "Mirage",
    "nano": "Calico",
    "necro": "Necro",
    "nurse": "Nurse",
    "operative": "Operative",
    "pocket": "Pocket",
    "priest": "Priest",
    "prof_dynamo": "Prof. Dynamo",
    "punkgoat": "Punkgoat",
    "ratking": "Ratking",
    "shiv": "Shiv",
    "shiv_ult": "Shiv (Ult)",
    "synth": "Pocket (Synth)",
    "unicorn": "Unicorn",
    "vampirebat": "Vampirebat",
    "vindicta": "Vindicta (Crow)",
    "viper": "Vyper",
    "viscous": "Viscous",
    "warden": "Warden",
    "werewolf": "Werewolf",
    "wraith": "Wraith",
    "wraith_gen_man": "Wraith (Gen Man)",
    "wraith_magician": "Wraith (Magician)",
    "wrecker": "Wrecker",
    "yamato_v2": "Yamato",
}

WEAPON_KEYWORDS = (
    "gun", "rifle", "pistol", "shotgun", "sword", "dagger", "bat", "bow",
    "arrow", "mortar", "crossbow", "bomb", "turret", "weapon", "clawball",
)

HAT_COSMETIC_KEYWORDS = (
    "hat", "mask", "crown", "armor", "hair_spray", "glasses", "visor",
    "cape", "scarf", "wing", "wig", "fedora", "helm",
)

_VPK_INDEX_CACHE: dict[str, list["AssetEntry"]] = {}


@dataclass(frozen=True)
class AssetEntry:
    vpk_path: str
    name: str
    category: str
    hero_group: str
    slug: str

    def is_cached(self) -> bool:
        if self.vpk_path == "models/heroes_wip/abrams/abrams.vmdl_c" and extract_game_model.ABRAMS_GLB.exists():
            return True
        return _any_model(self.slug, "model.glb") is not None


_FOLDERS: dict[tuple[str, int], dict[str, list[str]]] = {}


def _any_model(slug: str, name: str) -> Path | None:
    """The newest one there is of a model, whichever game it was read from."""
    try:
        key = (str(ASSETS_CACHE_DIR), ASSETS_CACHE_DIR.stat().st_mtime_ns)
        if key not in _FOLDERS:
            by_slug: dict[str, list[str]] = {}
            for d in os.listdir(ASSETS_CACHE_DIR):
                for s in (d, d.rpartition("_")[0]):
                    by_slug.setdefault(s, []).append(d)
            _FOLDERS.clear()
            _FOLDERS[key] = by_slug
        found = [f for d in _FOLDERS[key].get(slug, []) if (f := ASSETS_CACHE_DIR / d / name).exists()]
    except (OSError, KeyError):
        return None
    return max(found, key=lambda f: f.stat().st_mtime, default=None)


def _which_game(pak: Path) -> str:
    """Stands for one Deadlock folder in the state it has now: another folder, or the same one after an update, may hold another model."""
    st = pak.stat()
    return hashlib.sha1(f"{str(pak.resolve()).lower()}|{st.st_size}|{int(st.st_mtime)}".encode()).hexdigest()[:8]


def _make_slug(vpk_path: str) -> str:
    stem = Path(vpk_path).stem
    h = hashlib.sha1(vpk_path.encode("utf-8")).hexdigest()[:8]
    safe = re.sub(r"[^a-zA-Z0-9_]+", "_", stem).strip("_").lower()
    return f"{safe}_{h}"


def _pretty_name(vpk_path: str, hero_folder: str = "") -> str:
    stem = Path(vpk_path).stem
    if hero_folder and stem in (hero_folder, hero_folder.split("_v")[0]):
        return HERO_DISPLAY_NAMES.get(hero_folder, hero_folder.replace("_", " ").title())
    clean = stem.replace("_model", "").replace("_fx", "").replace("_", " ").strip().title()
    return clean


def scan_deadlock_assets(deadlock_dir: str | Path | None = None) -> list[AssetEntry]:
    dl_dir = Path(deadlock_dir) if deadlock_dir else extract_game_model._find_deadlock_dir()
    vpk_path = dl_dir / "pak01_dir.vpk"
    key = str(vpk_path.resolve())
    if key in _VPK_INDEX_CACHE:
        return _VPK_INDEX_CACHE[key]
    if not vpk_path.exists():
        return []

    _, entries = extract_tf2_taunts.load_vpk_index(vpk_path)
    out: list[AssetEntry] = []
    seen_paths: set[str] = set()

    for k in sorted(entries):
        if not k.endswith(".vmdl_c"):
            continue
        lk = k.lower()
        if any(bad in lk for bad in ("_prefabs", "/piece_", "blockout", "skybox", "collision")):
            continue

        parts = k.split("/")
        if lk.startswith(("models/heroes_wip/", "models/heroes_staging/", "models/heroes/")):
            hero_folder = parts[2] if len(parts) > 2 else "misc"
            stem = Path(k).stem.lower()
            base_h = hero_folder.split("_v")[0].lower()
            is_main_hero = (
                len(parts) == 4 and (stem == hero_folder.lower() or stem == base_h or stem == f"{base_h}_basebody")
            ) or (k == "models/heroes_staging/tengu/tengu_v2/tengu.vmdl_c") or (k == "models/heroes_staging/nano/nano_v2/nano.vmdl_c")
            if is_main_hero:
                cat = "Characters"
                disp = HERO_DISPLAY_NAMES.get(hero_folder, hero_folder.replace("_", " ").title())
            elif any(w in lk for w in WEAPON_KEYWORDS):
                cat = "Weapons"
                disp = _pretty_name(k, hero_folder)
            elif any(w in lk for w in HAT_COSMETIC_KEYWORDS):
                cat = "Hats & Cosmetics"
                disp = _pretty_name(k, hero_folder)
            else:
                cat = "Accessories"
                disp = _pretty_name(k, hero_folder)
            hero_grp = HERO_DISPLAY_NAMES.get(hero_folder, hero_folder.replace("_", " ").title())
        elif lk.startswith("models/abilities/"):
            if any(w in lk for w in WEAPON_KEYWORDS):
                cat = "Weapons"
            elif any(w in lk for w in HAT_COSMETIC_KEYWORDS):
                cat = "Hats & Cosmetics"
            else:
                cat = "Accessories"
            hero_grp = "Abilities"
            disp = _pretty_name(k)
        elif lk.startswith(("models/props_gameplay/", "models/hideout/", "models/items/", "models/props/")):
            cat = "Props"
            hero_grp = parts[1].replace("_", " ").title()
            disp = _pretty_name(k)
        elif lk.startswith(("models/npc_units/", "models/npc/")):
            if "piece_" in lk or len(parts) > 5:
                continue
            cat = "Props"
            hero_grp = "NPCs"
            disp = _pretty_name(k)
        else:
            continue

        if k in seen_paths:
            continue
        seen_paths.add(k)
        out.append(AssetEntry(
            vpk_path=k,
            name=disp,
            category=cat,
            hero_group=hero_grp,
            slug=_make_slug(k),
        ))

    cat_order = {"Characters": 0, "Weapons": 1, "Hats & Cosmetics": 2, "Accessories": 3, "Props": 4}
    out.sort(key=lambda a: (cat_order.get(a.category, 9), a.name.lower()))
    _VPK_INDEX_CACHE[key] = out
    return out


def _write_hidden_parts(exe: Path, pak: Path, vpk_path: str, out: Path) -> None:
    """Models hold variants that only show at times (Billy's rage outline, a second head). Remember which ones the game hides by default."""
    def block(name: str) -> str:
        return subprocess.run([str(exe), "-i", str(pak), "-f", vpk_path, "-b", name], capture_output=True, text=True, encoding="utf-8", errors="replace",
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout

    data = block("DATA")
    default, masks = re.search(r"m_nDefaultMeshGroupMask\s*=\s*(\d+)", data), re.search(r"m_refMeshGroupMasks\s*=\s*\[([^\]]*)\]", data)
    if not default or not masks:
        return
    shown = [int(x) & int(default[1]) != 0 for x in re.findall(r"\d+", masks[1])]
    names = {int(i): n for n, i in re.findall(r'm_Name\s*=\s*"([^"]*)"\s*m_nMeshIndex\s*=\s*(\d+)', block("CTRL"))}
    hidden = [n for i, n in sorted(names.items()) if i < len(shown) and not shown[i]] if any(shown) else []
    tmp = out.with_name(f"{out.name}.{os.getpid()}.{threading.get_ident()}")
    tmp.write_text(json.dumps(hidden), encoding="utf-8")
    try:
        os.replace(tmp, out)
    except OSError:
        tmp.unlink(missing_ok=True)


def extract_asset_glb(
    vpk_path: str,
    deadlock_dir: str | Path | None = None,
    with_anims: bool = False,
    force: bool = False,
    log_cb: Callable[[str], None] = print,
) -> Path:
    """The model as a GLB, with a list of the parts that are hidden by default next to it."""
    glb = _extract_glb(vpk_path, deadlock_dir, with_anims, force, log_cb)
    parts = glb.with_suffix(".hidden.json")
    if not parts.exists() or parts.stat().st_mtime < glb.stat().st_mtime:
        pak = (Path(deadlock_dir) if deadlock_dir else extract_game_model._find_deadlock_dir()) / "pak01_dir.vpk"
        if pak.exists():
            _write_hidden_parts(extract_game_model.ensure_vrf_cli(log_cb=log_cb), pak, vpk_path, parts)
    return glb


def _extract_glb(
    vpk_path: str,
    deadlock_dir: str | Path | None = None,
    with_anims: bool = False,
    force: bool = False,
    log_cb: Callable[[str], None] = print,
) -> Path:
    dl_dir = Path(deadlock_dir) if deadlock_dir else extract_game_model._find_deadlock_dir()
    pak_path = dl_dir / "pak01_dir.vpk"

    slug, name = _make_slug(vpk_path), "model_anims.glb" if with_anims else "model.glb"
    if not pak_path.exists():
        old = _any_model(slug, name)
        if old is None and vpk_path == "models/heroes_wip/abrams/abrams.vmdl_c" and extract_game_model.ABRAMS_GLB.exists():
            old = extract_game_model.ABRAMS_GLB
        if old is None or force:
            raise FileNotFoundError(f"Deadlock pak01_dir.vpk not found at {pak_path}")
        return old

    target_dir = ASSETS_CACHE_DIR / f"{slug}_{_which_game(pak_path)}"
    target_glb = target_dir / name
    if target_glb.exists() and not force:
        cache_care.touch_folder(target_dir)
        return target_glb

    exe = extract_game_model.ensure_vrf_cli(log_cb=log_cb)
    target_dir.mkdir(parents=True, exist_ok=True)
    cache_care.touch_folder(target_dir)

    with tempfile.TemporaryDirectory(prefix="s2v_asset_") as tmp:
        tmp_dir = Path(tmp)
        cmd = [
            str(exe),
            "-i", str(pak_path),
            "-f", vpk_path,
            "-d",
            "--gltf_export_format", "glb",
            "--gltf_export_materials",
        ]
        if with_anims:
            cmd.append("--gltf_export_animations")
        cmd.extend(["--game", str(dl_dir), "-o", str(tmp_dir)])

        log_cb(f"Extracting {vpk_path} (anims={with_anims})...")
        for _try in range(2):
            proc = subprocess.run(cmd, capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if proc.returncode == 0:
                break
        if proc.returncode != 0:
            raise RuntimeError(f"Source2Viewer-CLI failed for {vpk_path}:\n{proc.stdout}\n{proc.stderr}")

        glbs = list(tmp_dir.rglob("*.glb"))
        if not glbs:
            raise RuntimeError(f"No .glb generated for {vpk_path}.\n{proc.stdout}\n{proc.stderr}")
        glb_src = glbs[0]
        pngs = list(glb_src.parent.glob("*.png"))
        for png in pngs:
            shutil.copy2(png, target_dir / png.name)
        part = target_glb.with_name(f"{target_glb.name}.{os.getpid()}")
        shutil.copy2(glb_src, part)
        os.replace(part, target_glb)
        log_cb(f"Cached {target_glb.name} ({target_glb.stat().st_size:,} bytes, {len(pngs)} textures)")
    cache_care.touch_folder(target_dir)
    return target_glb
