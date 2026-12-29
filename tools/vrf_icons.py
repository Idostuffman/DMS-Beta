"""Source 2 compiled icon/texture reader and Deadlock item icon exporter/importer."""

from __future__ import annotations

import io
import json
import re
import shutil
import struct
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

VTEX_FORMATS = {
    1: "DXT1",
    2: "DXT5",
    3: "I8",
    4: "RGBA8888",
    16: "PNG_RGBA8888",
    18: "PNG_DXT5",
    20: "BC7",
    28: "BGRA8888",
}

_SLOT_ORDER = {"EItemSlotType_WeaponMod": 0, "EItemSlotType_Armor": 1, "EItemSlotType_Tech": 2}
_SLOT_NAMES = {"EItemSlotType_WeaponMod": "Weapon", "EItemSlotType_Armor": "Vitality", "EItemSlotType_Tech": "Spirit"}
_ITEM_CACHE: dict[str, list[dict[str, Any]]] = {}
_ABILITY_CACHE: dict[str, list[dict[str, Any]]] = {}


def read_blocks(raw: bytes) -> tuple[int, dict[str, tuple[int, bytes]]]:
    """Parse a Source 2 compiled resource header and return `(resource_version, {tag: (abs_offset, data)})`."""
    if len(raw) < 16:
        raise ValueError("Resource too small")
    _fsize, _hver, res_ver, block_offset, block_count = struct.unpack_from("<IHHII", raw, 0)
    pos = 8 + block_offset
    blocks: dict[str, tuple[int, bytes]] = {}
    for _ in range(block_count):
        if pos + 12 > len(raw):
            break
        tag = raw[pos:pos + 4].decode("ascii", "replace")
        off_rel, bsz = struct.unpack_from("<II", raw, pos + 4)
        abs_off = pos + 4 + off_rel
        blocks[tag] = (abs_off, raw[abs_off:abs_off + bsz])
        pos += 12
    return res_ver, blocks


def read_vsvg(raw: bytes) -> str:
    """Port of VRF `Panorama.Read`: extract UTF-8 SVG text directly from a compiled `.vsvg_c`."""
    res_ver, blocks = read_blocks(raw)
    if "DATA" not in blocks:
        raise ValueError("No DATA block in .vsvg_c")
    data = blocks["DATA"][1]
    if len(data) < 6:
        raise ValueError("DATA block too small")
    _crc32, img_count = struct.unpack_from("<IH", data, 0)
    pos = 6
    for _ in range(img_count):
        nul = data.find(b"\x00", pos)
        if nul < 0:
            raise ValueError("Invalid Panorama ImageEntry")
        pos = nul + 1 + 4 + (4 if res_ver >= 3 else 0)
    svg = data[pos:].decode("utf-8", errors="replace").strip()
    if "<svg" not in svg.lower():
        raise ValueError("No <svg> payload in .vsvg_c")
    return svg


def read_vtex_header(raw: bytes) -> dict[str, Any] | None:
    """Port of VRF `Texture.Read`: parse `.vtex_c` DATA header without spawning an external CLI."""
    try:
        _res_ver, blocks = read_blocks(raw)
    except (ValueError, struct.error):
        return None
    if "DATA" not in blocks:
        return None
    data_off, data = blocks["DATA"]
    if len(data) < 40:
        return None
    _tver, _tflags = struct.unpack_from("<HH", data, 0)
    w, h, depth, fmt_id, mips = struct.unpack_from("<HHHBB", data, 20)
    _picmip0, extra_off, extra_cnt = struct.unpack_from("<III", data, 28)
    is_sheet = False
    is_lz4 = False
    if extra_cnt > 0:
        epos = 32 + extra_off
        for _ in range(min(extra_cnt, 16)):
            if epos + 12 > len(data):
                break
            etype, _eoff, _esz = struct.unpack_from("<III", data, epos)
            if etype == 2:
                is_sheet = True
            elif etype == 3:
                is_lz4 = True
            epos += 12
    return {
        "w": int(w),
        "h": int(h),
        "depth": int(depth),
        "mips": int(mips),
        "format_id": int(fmt_id),
        "format": VTEX_FORMATS.get(fmt_id, f"FMT_{fmt_id}"),
        "data_end": data_off + len(data),
        "is_sheet": is_sheet,
        "is_lz4": is_lz4,
    }


def _decode_rgb565(c: np.ndarray) -> np.ndarray:
    r = ((c >> 11) & 0x1F) * 255 // 31
    g = ((c >> 5) & 0x3F) * 255 // 63
    b = (c & 0x1F) * 255 // 31
    return np.stack([r, g, b], axis=-1).astype(np.int32)


def _decode_dxt_colors(c0_u16: np.ndarray, c1_u16: np.ndarray, bits_u32: np.ndarray, force_4color: bool) -> np.ndarray:
    """Decode `(N,)` DXT color blocks into `(N, 16, 4)` RGBA uint8."""
    c0 = _decode_rgb565(c0_u16)
    c1 = _decode_rgb565(c1_u16)
    use4 = force_4color | (c0_u16 > c1_u16)
    c2 = np.where(use4[:, None], (2 * c0 + c1 + 1) // 3, (c0 + c1) // 2)
    c3 = np.where(use4[:, None], (c0 + 2 * c1 + 1) // 3, 0)
    pal = np.zeros((len(c0_u16), 4, 4), dtype=np.uint8)
    pal[:, 0, :3] = c0
    pal[:, 1, :3] = c1
    pal[:, 2, :3] = c2
    pal[:, 3, :3] = c3
    pal[:, :, 3] = 255
    if not force_4color:
        pal[~use4, 3, 3] = 0
    shifts = np.arange(0, 32, 2, dtype=np.uint32)[None, :]
    idx = (bits_u32[:, None] >> shifts) & 0x3
    return np.take_along_axis(pal, idx[:, :, None].repeat(4, axis=2), axis=1)


def _decode_dxt1(buf: bytes, w: int, h: int) -> Image.Image:
    bw, bh = max(1, (w + 3) // 4), max(1, (h + 3) // 4)
    arr = np.frombuffer(buf[:bw * bh * 8], dtype=np.uint8).reshape(bw * bh, 8)
    c0 = arr[:, 0].astype(np.uint16) | (arr[:, 1].astype(np.uint16) << 8)
    c1 = arr[:, 2].astype(np.uint16) | (arr[:, 3].astype(np.uint16) << 8)
    bits = (
        arr[:, 4].astype(np.uint32)
        | (arr[:, 5].astype(np.uint32) << 8)
        | (arr[:, 6].astype(np.uint32) << 16)
        | (arr[:, 7].astype(np.uint32) << 24)
    )
    rgba = _decode_dxt_colors(c0, c1, bits, force_4color=False)
    img = rgba.reshape(bh, bw, 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(bh * 4, bw * 4, 4)
    return Image.fromarray(img[:h, :w], "RGBA")


def _decode_dxt5(buf: bytes, w: int, h: int) -> Image.Image:
    bw, bh = max(1, (w + 3) // 4), max(1, (h + 3) // 4)
    arr = np.frombuffer(buf[:bw * bh * 16], dtype=np.uint8).reshape(bw * bh, 16)
    a0 = arr[:, 0].astype(np.int32)
    a1 = arr[:, 1].astype(np.int32)
    ap = np.zeros((bw * bh, 8), dtype=np.uint8)
    ap[:, 0] = a0
    ap[:, 1] = a1
    gt = a0 > a1
    for k in range(6):
        if gt.any():
            ap[gt, 2 + k] = ((6 - k) * a0[gt] + (1 + k) * a1[gt] + 3) // 7
        if (~gt).any() and k < 4:
            ap[~gt, 2 + k] = ((4 - k) * a0[~gt] + (1 + k) * a1[~gt] + 2) // 5
    if (~gt).any():
        ap[~gt, 6] = 0
        ap[~gt, 7] = 255
    abits = np.zeros(bw * bh, dtype=np.uint64)
    for b_i in range(6):
        abits |= arr[:, 2 + b_i].astype(np.uint64) << (8 * b_i)
    ashifts = np.arange(0, 48, 3, dtype=np.uint64)[None, :]
    aidx = ((abits[:, None] >> ashifts) & 0x7).astype(np.intp)
    alpha = np.take_along_axis(ap, aidx, axis=1)

    c0 = arr[:, 8].astype(np.uint16) | (arr[:, 9].astype(np.uint16) << 8)
    c1 = arr[:, 10].astype(np.uint16) | (arr[:, 11].astype(np.uint16) << 8)
    cbits = (
        arr[:, 12].astype(np.uint32)
        | (arr[:, 13].astype(np.uint32) << 8)
        | (arr[:, 14].astype(np.uint32) << 16)
        | (arr[:, 15].astype(np.uint32) << 24)
    )
    rgba = _decode_dxt_colors(c0, c1, cbits, force_4color=True)
    rgba[:, :, 3] = alpha
    img = rgba.reshape(bh, bw, 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(bh * 4, bw * 4, 4)
    return Image.fromarray(img[:h, :w], "RGBA")


def decode_vtex(raw: bytes) -> Image.Image | None:
    """Decode uncompressed or DXT1/DXT5/PNG `.vtex_c` bytes into an RGBA PIL Image, or `None` to fall back."""
    info = read_vtex_header(raw)
    if not info or info["is_sheet"] or info["is_lz4"] or info["depth"] > 1 or info["w"] <= 0 or info["h"] <= 0:
        return None
    w, h, fmt, start = info["w"], info["h"], info["format_id"], info["data_end"]
    if fmt in (16, 18):
        sig = raw.find(b"\x89PNG\r\n\x1a\n", start)
        if sig < 0:
            return None
        try:
            with Image.open(io.BytesIO(raw[sig:])) as im:
                return im.convert("RGBA")
        except OSError:
            return None
    if fmt in (4, 28):
        need = w * h * 4
        if len(raw) < start + need:
            return None
        arr = np.frombuffer(raw[-need:], dtype=np.uint8).reshape(h, w, 4)
        if fmt == 28:
            arr = arr[:, :, [2, 1, 0, 3]]
        return Image.fromarray(arr.copy(), "RGBA")
    return None


def _loc_names(game: Any) -> dict[str, str]:
    p = game.dir / "resource" / "localization" / "citadel_gc_mod_names" / "citadel_gc_mod_names_english.txt"
    if not p.is_file():
        return {}
    out: dict[str, str] = {}
    txt = p.read_text(encoding="utf-8-sig", errors="replace")
    for m in re.finditer(r'^\s*"([^"]+)"\s+"((?:[^"\\]|\\.)*)"', txt, re.M):
        key, val = m[1], m[2].replace('\\"', '"')
        if not key.endswith("_search"):
            out[key] = val
    return out


def item_catalog(game: Any) -> list[dict[str, Any]]:
    """All Deadlock shop items (`upgrade_*`) with localized names, slot, tier, and icon game path."""
    stamp = game.stamp
    if stamp in _ITEM_CACHE:
        return _ITEM_CACHE[stamp]
    if "scripts/abilities.vdata_c" not in game.files:
        return []
    f = next(iter(game.decompile("scripts/abilities.vdata_c").rglob("*.vdata")), None)
    if f is None:
        return []
    txt = f.read_text(encoding="utf-8", errors="replace")
    loc = _loc_names(game)
    blocks = list(re.finditer(r"^\t(upgrade_\w+)\s*=\s*$", txt, re.M))
    out: list[dict[str, Any]] = []
    seen_paths: set[str] = set()
    for i, m in enumerate(blocks):
        item_id = m[1]
        if item_id == "upgrade_base":
            continue
        chunk = txt[m.end():blocks[i + 1].start() if i + 1 < len(blocks) else len(txt)]
        im = re.search(r'm_str(?:ShopIconLarge|AbilityImage)\s*=\s*panorama:"([^"]+)"', chunk)
        if not im:
            continue
        raw_rel = im[1].replace("s2r://", "").replace("file://{images}", "panorama/images")
        candidates = (
            raw_rel.replace(".psd", "_psd.vtex_c").replace(".png", "_png.vtex_c").replace(".svg", ".vsvg_c"),
            raw_rel + "_c",
            re.sub(r"\.\w+$", ".vsvg_c", raw_rel),
        )
        rel = next((c for c in candidates if c in game.files), "")
        if not rel or rel in seen_paths:
            continue
        seen_paths.add(rel)
        slot_m = re.search(r'm_eItemSlotType\s*=\s*"([^"]+)"', chunk)
        tier_m = re.search(r'm_iItemTier\s*=\s*"([^"]+)"', chunk)
        slot_raw = slot_m[1] if slot_m else ""
        slot = _SLOT_NAMES.get(slot_raw, "Other")
        tier = tier_m[1].replace("EModTier_", "") if tier_m else ""
        name = loc.get(item_id) or re.sub(r"^upgrade_", "", item_id).replace("_", " ").title()
        tag = f"{slot} T{tier}" if tier else slot
        out.append({
            "id": item_id,
            "name": name,
            "slot": slot,
            "tier": tier,
            "path": rel,
            "label": f"{name}  ·  {tag}" if tag else name,
            "_order": (_SLOT_ORDER.get(slot_raw, 9), int(tier) if tier.isdigit() else 9, name.lower()),
        })
    out.sort(key=lambda x: x["_order"])
    for x in out:
        x.pop("_order", None)
    _ITEM_CACHE[stamp] = out
    return out


def _hero_loc_names(game: Any) -> dict[str, str]:
    p = game.dir / "resource" / "localization" / "citadel_heroes" / "citadel_heroes_english.txt"
    if not p.is_file():
        return {}
    out: dict[str, str] = {}
    txt = p.read_text(encoding="utf-8-sig", errors="replace")
    for m in re.finditer(r'^\s*"([^"]+)"\s+"((?:[^"\\]|\\.)*)"', txt, re.M):
        out[m[1]] = m[2].replace('\\"', '"')
    return out


def ability_catalog(game: Any) -> list[dict[str, Any]]:
    """All Deadlock hero abilities with localized names, hero name, slot (1-4), and icon game path."""
    stamp = game.stamp
    if stamp in _ABILITY_CACHE:
        return _ABILITY_CACHE[stamp]
    if "scripts/abilities.vdata_c" not in game.files or "scripts/heroes.vdata_c" not in game.files:
        return []
    fa = next(iter(game.decompile("scripts/abilities.vdata_c").rglob("*.vdata")), None)
    fh = next(iter(game.decompile("scripts/heroes.vdata_c").rglob("*.vdata")), None)
    if fa is None or fh is None:
        return []
    atxt = fa.read_text(encoding="utf-8", errors="replace")
    htxt = fh.read_text(encoding="utf-8", errors="replace")
    loc = _hero_loc_names(game)
    heroes_by_id = {h["id"]: h["name"] for h in game.heroes()}


    bound: dict[str, tuple[str, str, str]] = {}
    slot_map = {"ESlot_Signature_1": "1", "ESlot_Signature_2": "2", "ESlot_Signature_3": "3", "ESlot_Signature_4": "4"}
    hblocks = list(re.finditer(r"^\t(hero_\w+)\s*=\s*$", htxt, re.M))
    for i, m in enumerate(hblocks):
        hid = m[1]
        if hid not in heroes_by_id:
            continue
        chunk = htxt[m.end():hblocks[i + 1].start() if i + 1 < len(hblocks) else len(htxt)]
        bm = re.search(r"m_mapBoundAbilities\s*=\s*\{([^}]*)\}", chunk, re.S)
        if not bm:
            continue
        for slot_raw, ab_id in re.findall(r'(\w+)\s*=\s*"([^"]+)"', bm[1]):
            if slot_raw in slot_map and ab_id not in bound:
                bound[ab_id] = (hid, heroes_by_id[hid], slot_map[slot_raw])


    ablocks = list(re.finditer(r"^\t([A-Za-z_]\w+)\s*=\s*$", atxt, re.M))
    out: list[dict[str, Any]] = []
    seen_paths: set[str] = set()
    for i, m in enumerate(ablocks):
        ab_id = m[1]
        if ab_id not in bound:
            continue
        chunk = atxt[m.end():ablocks[i + 1].start() if i + 1 < len(ablocks) else len(atxt)]
        im = re.search(r'm_strAbilityImage\s*=\s*panorama:"([^"]+)"', chunk)
        if not im:
            continue
        raw_rel = im[1].replace("s2r://", "").replace("file://{images}", "panorama/images")
        candidates = (
            raw_rel.replace(".psd", "_psd.vtex_c").replace(".png", "_png.vtex_c").replace(".svg", ".vsvg_c"),
            raw_rel + "_c",
            re.sub(r"\.\w+$", ".vsvg_c", raw_rel),
        )
        rel = next((c for c in candidates if c in game.files), "")
        if not rel or rel in seen_paths:
            continue
        seen_paths.add(rel)
        hid, hname, slot = bound[ab_id]
        name = loc.get(ab_id) or re.sub(r"^(?:ability|citadel_ability)_", "", ab_id).replace("_", " ").title()
        out.append({
            "id": ab_id,
            "name": name,
            "hero_id": hid,
            "hero_name": hname,
            "slot": slot,
            "path": rel,
            "label": f"{name}  ·  {hname} ({slot})",
        })
    out.sort(key=lambda x: (x["hero_name"].lower(), x["slot"], x["name"].lower()))
    _ABILITY_CACHE[stamp] = out
    return out


def export_icon(game: Any, rel: str, out: Path) -> Path:
    """Export one icon (`rel`) as `.svg` (if vector drawing) or `.png`."""
    import drawing
    out.parent.mkdir(parents=True, exist_ok=True)
    if drawing.is_drawing(rel) and out.suffix.lower() == ".svg":
        out.write_text(drawing.text(game, rel), encoding="utf-8")
        return out
    shutil.copy2(drawing.png(game, rel), out)
    return out


def export_pack(game: Any, entries: list[tuple[str, str]], folder: Path) -> tuple[Path, int]:
    """Batch-export `(game_path, label)` icons into `folder` with `icon_pack.json` manifest."""
    import drawing
    folder.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, dict[str, str]] = {}
    used: set[str] = set()
    count = 0
    for rel, label in entries:
        stem = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(rel).name.split(".")[0]).strip("_") or "icon"
        ext = ".svg" if drawing.is_drawing(rel) else ".png"
        fname = stem + ext
        n = 2
        while fname.lower() in used:
            fname = f"{stem}_{n}{ext}"
            n += 1
        used.add(fname.lower())
        export_icon(game, rel, folder / fname)
        manifest[fname] = {"path": rel, "label": label}
        count += 1
    (folder / "icon_pack.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return folder / "icon_pack.json", count


def import_pack(folder: Path, known: dict[str, tuple[str, str]]) -> list[tuple[str, str, str]]:
    """Match `.png`/`.svg`/image files in `folder` to game paths and copy into `imports/`."""
    import modkit
    from app import mod_core as core
    manifest_file = folder / "icon_pack.json"
    manifest: dict[str, dict[str, str]] = {}
    if manifest_file.is_file():
        try:
            manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            manifest = {}
    exts = set(core.PICTURE_EXT)
    out: list[tuple[str, str, str]] = []
    for f in sorted(folder.iterdir()):
        if not f.is_file() or f.suffix.lower() not in exts:
            continue
        if f.name in manifest:
            rel = manifest[f.name].get("path", "")
            label = manifest[f.name].get("label", f.stem)
        elif f.stem.lower() in known:
            rel, label = known[f.stem.lower()]
        else:
            continue
        if rel:
            kept = modkit.keep_import(f)
            out.append((rel, kept, label))
    return out
