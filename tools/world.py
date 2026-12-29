"""The light and the sky of the match map and the Hideout."""

from __future__ import annotations

import os
import re
import struct
import threading
import zlib
from pathlib import Path
from typing import Any

import numpy as np

PLACES = {"match": ("Match map", "dl_midtown"), "hideout": ("Hideout", "dl_hideout")}
SANDBOX = "new_player_basics"
LIGHT = {"bright": ("Brightness", -1.0, 1.0, 0.0), "contrast": ("Contrast", 0.6, 1.5, 1.0), "color": ("Colour", 0.0, 2.0, 1.0), "warm": ("Cold to warm", -1.0, 1.0, 0.0), "glow": ("Glow", 0.0, 3.0, 1.0)}
SIZE = 32
_SKY_LOCK = threading.Lock()


def grade(rgb: np.ndarray, how: dict[str, Any]) -> np.ndarray:
    """Colours from 0 to 1 as they come out; the preview and the game's colour table use the same."""
    g = {k: min(hi, max(lo, float(how.get(k, std)))) for k, (_n, lo, hi, std) in LIGHT.items()}
    x = np.clip(np.asarray(rgb, np.float32), 0, 1)
    x = x ** (2 ** (-0.8 * g["bright"]))
    x = x * np.array([1 + 0.18 * g["warm"], 1 + 0.03 * g["warm"], 1 - 0.18 * g["warm"]], np.float32)
    x = np.clip((x - 0.4) * g["contrast"] + 0.4, 0, 1)
    grey = (x * np.array([0.2126, 0.7152, 0.0722], np.float32)).sum(axis=-1, keepdims=True)
    return np.clip(grey + (x - grey) * g["color"], 0, 1)


def places(game: Any) -> dict[str, dict[str, str]]:
    """The files the two maps use now; they change with the seasons. "sandbox": the Sandbox's own sky and light, which go with those of the match map."""
    import tempfile

    import modkit

    def find() -> dict[str, dict[str, str]]:
        out = {}
        for key, (_name, m) in {**PLACES, "sandbox": ("", SANDBOX)}.items():
            pak = Path(game.pak).parent / "maps" / f"{m}.vpk"
            if not pak.exists():
                continue
            with tempfile.TemporaryDirectory(dir=game.cache) as tmp:
                game._cli("-i", str(pak), "-f", f"maps/{m}/entities/default_ents.vents_c", "-o", tmp + "/", "-d", "-q")
                f = next((x for x in Path(tmp).rglob("*") if x.is_file()), None)
                text = f.read_text(encoding="utf-8", errors="replace") if f else ""
            sky, post = (max(got, key=got.count) if (got := re.findall(pat, text)) else "" for pat in (r'skyname\s+resource_name:"([^"]+\.vmat)"', r'postprocessing\s+resource_name:"([^"]+\.vpost)"'))
            out[key] = {"sky": sky + "_c" if sky else "", "post": post + "_c" if post else ""}
        if not set(out) & set(PLACES):
            raise modkit.ModError("The game's maps were not found.")
        return out

    stats = [f.stat() for _n, m in (*PLACES.values(), ("", SANDBOX)) if (f := Path(game.pak).parent / "maps" / f"{m}.vpk").exists()]
    kept = game.cache / f"places_{zlib.crc32(repr([(s.st_size, s.st_mtime_ns) for s in stats]).encode()):08x}.pkl"
    got = modkit.load_cached(kept, find) if kept.exists() else find()
    if not kept.exists() and set(got) >= set(PLACES) and all(p["sky"] and p["post"] for p in got.values()):
        modkit.load_cached(kept, lambda: got)
    return got


def read_exr(data: bytes) -> np.ndarray:
    """[height, width, rgb] of a picture as the decompiler writes it: half or whole floats, plain or zipped."""
    pos, head = 8, {}
    while data[pos]:
        name, kind, pos = _word(data, pos), "", data.index(0, pos) + 1
        kind, pos = _word(data, pos), data.index(0, pos) + 1
        n = struct.unpack_from("<i", data, pos)[0]
        head[name], pos = (kind, data[pos + 4:pos + 4 + n]), pos + 4 + n
    pos += 1
    channels, c, i = [], head["channels"][1], 0
    while c[i]:
        name = _word(c, i)
        i = c.index(0, i) + 1
        channels.append((name, struct.unpack_from("<i", c, i)[0]))
        i += 16
    x0, y0, x1, y1 = struct.unpack("<4i", head["dataWindow"][1])
    w, h, pack = x1 - x0 + 1, y1 - y0 + 1, head["compression"][1][0]
    lines = {0: 1, 2: 1, 3: 16}.get(pack)
    if lines is None or any(k not in (1, 2) for _n, k in channels):
        raise ValueError("this kind of EXR is not read")
    size = {1: 2, 2: 4}
    out = np.zeros((h, w, 3), np.float32)
    for at in struct.unpack_from(f"<{-(-h // lines)}Q", data, pos):
        y, n = struct.unpack_from("<2i", data, at)
        raw, rows = data[at + 8:at + 8 + n], min(lines, h - (y - y0))
        want = rows * w * sum(size[k] for _n, k in channels)
        if pack and n < want:
            b = np.frombuffer(zlib.decompress(raw), np.uint8).astype(np.int64)
            b = (np.cumsum(b) - 128 * np.arange(len(b))).astype(np.uint8)
            mix, half = np.empty_like(b), (len(b) + 1) // 2
            mix[0::2], mix[1::2] = b[:half], b[half:]
            raw = mix.tobytes()
        p = 0
        for r in range(rows):
            for name, k in channels:
                if name in "RGB":
                    out[y - y0 + r, :, "RGB".index(name)] = np.frombuffer(raw, "<f2" if k == 1 else "<f4", w, p)
                p += w * size[k]
    return out


def _word(b: bytes, at: int) -> str:
    return b[at:b.index(0, at)].decode("latin1")


_SKY = {
    "cloud_strips": "", "cloud_strips_emissive": "", "light_test_dark": "", "light_test_default": "", "light_test_sky_default": "", "rural_horizon": "", "urban_horizon": "",
    "urban_horizon_even": "", "sky_dl_dusk_ibl": "", "light_test_wharf": "", "light_test_sunset_field": "", "light_test_golden_sunset_02": "", "sky_overcast_01_hdr": "",
    "dl_midtown_dusk_02": "Midtown dusk", "dl_midtown_halloween": "Midtown Halloween", "dl_midtown_winter_01": "Midtown winter", "light_test_belfast_sunset": "Golden clouds",
    "light_test_cambridge": "Old university", "light_test_citadel": "Glass towers", "light_test_city_night": "Grey field", "light_test_cloudy_sunset": "Pink clouds over a field",
    "light_test_evening_fog": "Evening fog", "light_test_evening_road": "Evening over water", "light_test_farm_field": "Silver clouds", "light_test_golden_sunset_01": "Golden haze",
    "light_test_golden_sunset_03": "Purple sunset", "light_test_golden_sunset_04": "Orange sunset", "light_test_kloppenheim_01": "Pale sun in mist", "light_test_limehouse": "Harbour",
    "light_test_psa_low_moon": "Crescent moon", "light_test_quarry": "Sun behind clouds", "light_test_road_dawn": "Coast road at dawn", "light_test_sky_industrial_sunset": "Wide field",
    "light_test_sky_night_basic": "Plain deep blue", "light_test_sky_overcast": "Rain clouds", "light_test_sky_procedural": "Plain dusk", "light_test_sky_sunny": "Clear blue",
    "light_test_sky_sunny_basic": "Bright noon", "light_test_sky_sunset": "Violet evening", "light_test_sky_sunset_2": "Torn yellow clouds", "light_test_sky_sunset_light": "Summer evening",
    "light_test_sky_sunset_light_only": "Low sun", "light_test_sunset_coast": "Rocky coast", "light_test_sunset_pier": "Pier", "new_york_sunset": "New York sunset", "night_urban_sky_01": "City night",
    "sky_dl_dusk02": "Yellow dusk", "sky_dl_dusk03": "Red dusk", "sky_dl_hideout_dusk01": "Hideout violet dusk", "sky_dl_hideout_storm_01": "Hideout storm",
    "sky_dl_hideout_sunset_clouds_01": "Hideout sunset", "sky_dl_hideout_sunset_clouds_01_winter": "Hideout winter sunset", "sky_dl_sandbox": "Sandbox",
    "sky_l4d_c1_1_hdr": "Dusty morning", "sky_l4d_c1_2_hdr": "Green dawn", "sky_l4d_c2m1_hdr": "Turquoise evening", "sky_l4d_c4m1_hdr": "Before the storm", "sky_l4d_c4m4_hdr": "Storm",
    "sky_l4d_c5_1_hdr": "Hazy day", "sky_l4d_night02_hdr": "Last light", "sky_l4d_predawn02_hdr": "Before sunrise", "sky_l4d_predawn03_hdr": "Peach clouds", "sky_l4d_rural02_hdr": "Blue evening",
    "sky_overcast_02_hdr": "Black and white", "sky_overcast_03_hdr": "Grey haze", "spruit_sunrise_4k": "Sunny meadow", "test_sky_burning_01": "Pink bay", "visdev_diorama": "Dark clouds at sunset",
}


def skies(game: Any) -> dict[str, str]:
    """The game's skies to choose from: material -> name. Test pictures of rooms and plain colours are left out."""
    from app.mod_core import nice
    out, used = {}, set()
    for f in sorted(f for f in game.files if f.startswith("materials/skybox/") and f.endswith(".vmat_c") and "/tests/" not in f):
        n = Path(f).stem.split(".")[0]
        if re.search(r"interior|studio|matte|cs2|prefab|cubemap|default_sky|fog_|_ref|hosekwilkie|neutral|sculpture|lightingonly", n):
            continue
        name = _SKY.get(n, nice(re.sub(r"^(light_test_|sky_dl_|sky_|dl_)", "", n)))
        if not name:
            continue
        while name in used:
            name += " (2)"
        used.add(name)
        out[f] = name
    return dict(sorted(out.items(), key=lambda kv: kv[1]))


def _texture(game: Any, vmat: str) -> str:
    return next((r + "_c" for r in game.references(vmat) if r.endswith(".vtex") and r + "_c" in game.files), "")


def sky_picture(game: Any, vmat: str) -> Path:
    """A small picture of a sky, as wide as it goes round."""
    import modkit
    out = game.cache / "png" / f"sky_{modkit.slug(vmat)}.jpg"
    if out.exists():
        return out
    with _SKY_LOCK:
        return out if out.exists() else _draw_sky(game, vmat, out)


def _draw_sky(game: Any, vmat: str, out: Path) -> Path:
    import tempfile

    from PIL import Image

    import modkit
    tex = _texture(game, vmat)
    if not tex:
        raise modkit.ModError(f"{Path(vmat).stem} has no picture of its own.")
    with tempfile.TemporaryDirectory(dir=game.cache) as tmp:
        game._cli("-i", str(game.loose(tex)), "-o", tmp + "/", "-d", "-q")
        f = next((x for x in Path(tmp).rglob("*") if x.suffix in (".exr", ".png")), None)
        if f is None:
            raise modkit.ModError(f"Could not read the sky {Path(vmat).stem}.")
        if f.suffix == ".png":
            im = Image.open(f).convert("RGB")
        else:
            a = read_exr(f.read_bytes())
            step = max(1, a.shape[1] // 512)
            a = np.nan_to_num(a[::step, ::step]).clip(0, 1e4)
            a = a * (0.35 / max(float(np.median(a.mean(axis=2))), 1e-3)) ** 0.6
            im = Image.fromarray((((a / (1 + a)) * 1.25).clip(0, 1) ** (1 / 2.2) * 255).astype(np.uint8))
    im = im.resize((512, 256), Image.Resampling.LANCZOS)
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_suffix(f".{os.getpid()}.part")
    im.save(part, "JPEG", quality=88)
    part.replace(out)
    return out


def own_sky(im: Any) -> Any:
    """Twice as wide as high, which is once around and from straight down to straight up."""
    from PIL import Image
    im = im.convert("RGB")
    w, h = im.size
    if w > 2 * h:
        x = (w - 2 * h) // 2
        im = im.crop((x, 0, x + 2 * h, h))
    elif w < 2 * h:
        y = (h - w // 2) // 2
        im = im.crop((0, y, w, y + w // 2))
    wide = min(4096, max(1024, 1 << round(np.log2(im.width))))
    return im.resize((wide, wide // 2), Image.Resampling.LANCZOS)


def _light(game: Any, post: str, how: dict[str, Any], cc: Any) -> dict[str, bytes]:
    text = next(game.decompile(post).rglob("*.vpost")).read_text(encoding="utf-8")
    glow = min(LIGHT["glow"][2], max(LIGHT["glow"][1], float(how.get("glow", 1))))
    if glow != 1:
        text = re.sub(r"(m_fl(?:Bloom|ScreenBloom|BlurBloom|ComputeBloom)Strength = )([\d.eE+-]+)", lambda m: f"{m[1]}{float(m[2]) * glow:g}", text)
    if any(k != "glow" for k in how):
        old = re.search(r"\{\s*_class = \"CColorLookupColorCorrectionLayer\".*?m_lut =\s*\[(.*?)\]\s*m_nDim = (\d+)\s*\},?", text, re.S)
        if old:
            table = np.array(re.findall(r"[-\d.eE+]+", old[1]), np.float32).reshape(-1, 3)
            n, text = int(old[2]), text[:old.start()] + text[old.end():]
        else:
            n = SIZE
            t = np.linspace(0, 1, n, dtype=np.float32)
            b, g, r = np.meshgrid(t, t, t, indexing="ij")
            table = np.stack([r, g, b], -1).reshape(-1, 3)
        nums = ", ".join(f"{x:.5f}" for x in grade(table, how).reshape(-1))
        layer = ('{\n_class = "CColorLookupColorCorrectionLayer"\nm_name = "Colours"\nm_nOpacityPercent = 100\nm_bVisible = true\nm_pLayerMask = null\n'
                 f'm_fileName = "colours.raw"\nm_lut = [ {nums} ]\nm_nDim = {n}\n}},\n')
        end = text.rindex("]", 0, text.rindex("}"))
        text = text[:end] + layer + text[end:]
    f = cc.content / post[:-2]
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")
    return cc.run([post[:-2]])


def _sky(game: Any, mine: str, source: str, own: str, bright: float, cc: Any) -> dict[str, bytes]:
    import shutil

    import modkit
    src = game.decompile(source)
    vals = next(src.rglob("*.vmat")).read_text(encoding="utf-8")
    old = re.search(r'"SkyTexture"\s+"([^"]+)"', vals)
    if not old:
        raise modkit.ModError("This sky has no picture that could be used.")
    pic = old[1]
    if own:
        pic = f"materials/skybox/dms_{Path(mine).stem.split('.')[0]}.png"
        (cc.content / pic).parent.mkdir(parents=True, exist_ok=True)
        own_sky(modkit.open_picture(modkit.source_path(own))).save(cc.content / pic)
    else:
        (cc.content / pic).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / pic, cc.content / pic)
    vals = vals.replace(old[1], pic)
    vals = re.sub(r'("g_flRenderOnlyExposureBias"\s+")([^"]*)"', lambda m: f'{m[1]}{float(m[2] or 0) + bright:g}"', vals)
    f = cc.content / mine[:-2]
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(vals, encoding="utf-8")
    return cc.run([mine[:-2]])


def _changed(e: dict[str, Any]) -> list[str]:
    return [k for k in PLACES if (e.get("sky") or {}).get(k) or (e.get("textures") or {}).get(k)]


def _skies_of(now: dict[str, dict[str, str]], key: str) -> list[str]:
    """The sky files of a place; the match sky is also the Sandbox's, so that it can be tested there."""
    return list(dict.fromkeys(f for k in ((key, "sandbox") if key == "match" else (key,)) if (f := now.get(k, {}).get("sky"))))


def touched(game: Any, e: dict[str, Any]) -> set[str]:
    """The game files it changes."""
    now = places(game)
    return ({p["post"] for p in now.values()} if e.get("light") else set()) | {f for k in _changed(e) for f in _skies_of(now, k)}


def build(game: Any, e: dict[str, Any], cc: Any) -> dict[str, bytes]:
    from modkit import ModError
    out: dict[str, bytes] = {}
    now = places(game)
    late = "could not be read. If Steam is updating Deadlock, wait until it is done and try again."
    if e.get("light"):
        if not any(p["post"] for p in now.values()):
            raise ModError(f"The light of the maps {late}")
        for post in dict.fromkeys(p["post"] for p in now.values() if p["post"]):
            out.update(_light(game, post, e["light"], cc))
    for key in _changed(e):
        how, own, mine = (e.get("sky") or {}).get(key) or {}, (e.get("textures") or {}).get(key, ""), now.get(key, {}).get("sky")
        if not mine:
            raise ModError(f"The sky of the {PLACES[key][0].lower()} {late}")
        if not own and how.get("from") and how["from"] not in game.files:
            raise ModError(f"The game no longer has the sky you chose for the {PLACES[key][0].lower()}. Choose another one in the Map window.")
        for f in _skies_of(now, key):
            out.update(_sky(game, f, how["from"] if how.get("from") in game.files else mine, own, float(how.get("bright", 0)), cc))
    return out


def detail(e: dict[str, Any]) -> str:
    skies_ = [PLACES[k][0].lower() for k in _changed(e)]
    return ", ".join(["light"] * bool(e.get("light")) + [f"sky of the {k}" for k in skies_])
