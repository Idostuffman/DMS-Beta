"""What is on the screen while playing: health bar, crosshair, minimap and the rest, with the interface's colours and fonts."""

from __future__ import annotations

import colorsys
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

import numpy as np

HUD, HEALTH, NUMBERS, GUN, GOLD = "hud", "hud_health", "hud_health_container", "ability_hud_elements/element_gun", "hud_gold_and_ap_container"
BASE, COMMON = "citadel_base_styles", "hud_common"


@dataclass(frozen=True)
class Part:
    name: str
    select: str
    box: tuple[int, int, int, int]
    fixed: tuple[int, int]
    sheet: str = HUD
    own: float = 1.0
    around: float = 1.0


PARTS = {
    "health": Part("Health bar", "#HealthBarContent", (416, 660, 173, 272), (465, 832), NUMBERS, around=1.2),
    "abilities": Part("Abilities", "#AbilitiesContainer", (780, 949, 443, 127), (960, 1080)),
    "souls": Part("Souls and level", "#gold_and_ap_container", (20, 880, 223, 60), (20, 940), GOLD),
    "items": Part("Your items", "#ModsContainer", (26, 946, 461, 115), (22, 1064), own=1.2),
    "minimap": Part("Minimap", "#minimap_persp", (1511, 643, 377, 420), (1920, 1080)),
    "top": Part("Teams at the top", "#TopBar", (334, 0, 1246, 145), (960, 0)),
    "feed": Part("Kill messages", "#DataFeed", (0, 221, 406, 288), (0, 0)),
    "chat": Part("Chat", "#Chat", (785, 702, 182, 146), (960, 1080)),
}
LIMITS = {"size": (0.5, 2.0), "clear": (0.15, 1.0)}
FULL = {"size": 1.0, "clear": 1.0, "x": 0, "y": 0, "hide": False}


COLORS = {
    "friend": ("Friends", ("colorFriendly", "colorFriendlyHealthbar", "colorLocalHealthbar")),
    "enemy": ("Enemies and warnings", ("colorEnemy", "teamEnemyColor")),
    "text": ("Text", ("offWhite", "baseText")),
    "souls": ("Souls", ("shardColor", "soulColor")),
    "menu": ("Menus", ("deadlockGreen", "deadlockGreenLight", "deadlockGreenDark", "deadlockGreenDarker", "brandGreen", "ominousGreen", "deeplyOminousGreen")),
    "weapon": ("Weapon items", ("courageBrightColor", "courageLightColor", "courageColor", "courageDarkColor", "courageDarkerColor")),
    "vitality": ("Vitality items", ("fortitudeBrightColor", "fortitudeLightColor", "fortitudeColor", "fortitudeDarkColor", "fortitudeDarkerColor")),
    "spirit": ("Spirit items", ("spiritBrightColor", "spiritLightColor", "spiritColor", "spiritDarkColor", "spiritDarkerColor")),
    "team1": ("Orange team", ("team1Color", "team1ColorBright", "team1ColorDark", "team1ColorDarker")),
    "team2": ("Blue team", ("team2Color", "team2ColorBright", "team2ColorDark", "team2ColorDarker")),
}
FONTS = {"text": ("Text", ("sans", "block", "catalogFont")), "titles": ("Titles", ("serif", "oracle")), "numbers": ("Numbers", ("numericSans", "numericOracle", "numericBlock"))}

FAMILIES = {"Radiance": "radiance-regular.otf", "Reaver": "reaver-regular.otf", "Retail Demo": "retaildemo-regular.otf", "Retail Text Demo": "retailtextdemo-regular.otf", "Jost": "jost-regular.ttf",
            "VALVEOracle": "valveoracle-medium.ttf", "VALVEPulp": "valvepulp-bold.ttf", "Black Han Sans": "blackhansans-regular.ttf", "RocknRoll One": "rocknrollone-regular.ttf",
            "Hahmlet": "hahmlet-semibold.ttf", "Noto Sans KR": "notosanskr-regular.ttf", "Arial": "", "Verdana": "", "Tahoma": "", "Courier New": ""}
CROSS = "panorama/images/dms_hud/crosshair_png.vtex"
FILL, LOW = "panorama/images/dms_hud/health_png.vtex", "panorama/images/dms_hud/health_low_png.vtex"
GAME_FILL = "panorama/images/hud/healthbar/healthbar_fill_texture_png.vtex_c"
GAME_FRAME = "panorama/images/hud/healthbar/healthbar_frame_with_regen.vsvg_c"
GAME_FRAME_ALT = "panorama/images/hud/healthbar/healthbar_frame.vsvg_c"
GAME_MINIMAP = "panorama/images/minimap/base/minimap_midtown_mid_psd.vtex_c"
GAME_MINIMAP_FRAME = "panorama/images/minimap/base/minimap_frame_psd.vtex_c"
FONT_EXT = (".ttf", ".otf")
FONT_STATE = ".dms_fonts.json"
FONT_MARK_START = "<!-- Deadlock Modding Studio fonts -->"
FONT_MARK_END = "<!-- /Deadlock Modding Studio fonts -->"
_win_fonts: list[tuple[str, Path]] | None = None


def rel(name: str) -> str:
    return f"panorama/styles/{name}.vcss_c"


def sheet(game: Any, name: str) -> str:
    """The game's own style sheet as text."""
    from modkit import ModError
    f = next(iter(game.decompile(rel(name)).rglob("*.css")), None) if rel(name) in game.files else None
    if f is None:
        raise ModError(f"The game no longer has its style sheet {name}, so this part of the screen can't be changed at the moment.")
    return re.sub(r"\A/\*.*?\*/\s*", "", f.read_text(encoding="utf-8"), flags=re.S)


SHEETS = (HUD, HEALTH, NUMBERS, GUN, GOLD, BASE, COMMON)


def _start(game: Any, e: dict[str, Any], name: str) -> str:
    """What the change goes on top of: the game's own sheet, or the one of a mod that was merged before."""
    if f := (e.get("under") or {}).get(name):
        got = next(iter(game.decompile_file(Path(f), "*.*css").rglob("*.*css")), None)
        if got:
            return re.sub(r"\A/\*.*?\*/\s*", "", got.read_text(encoding="utf-8"), flags=re.S)
    return sheet(game, name)


def defines(text: str) -> dict[str, str]:
    return dict(re.findall(r"@define (\w+): ([^;]+);", text))


def family_files(folder: Path) -> dict[str, str]:
    """Fonts this PC has besides those of every Deadlock: added to the game's folder, and listed in its fonts.conf."""
    from PIL import ImageFont
    try:
        listed = {re.sub(r"\.\w+$", "", p).lower() for p in re.findall(r"<fontpattern>(.*?)</", (folder / "fonts.conf").read_text(encoding="utf-8", errors="replace"))}
    except OSError:
        return {}
    known = {re.split(r"-", v)[0] for v in FAMILIES.values() if v} | {"notosansjp", "notosanssc", "notosanstc", "notosansthai", "radiancem", "tetsubingothic", "valveoraclethai"}
    out = {}
    for f in sorted([*folder.glob("*.ttf"), *folder.glob("*.otf")]):
        if f.stem.lower() in listed and f.stem.lower().split("-")[0] not in known:
            try:
                out[ImageFont.truetype(str(f), 12).getname()[0]] = f.name
            except OSError:
                continue
    return out


def font_family(path: Path) -> str:
    """Read and sanitize the font family name from a .ttf or .otf file."""
    from PIL import ImageFont
    import modkit
    try:
        name = ImageFont.truetype(str(path), 12).getname()[0]
    except (OSError, ValueError):
        raise modkit.ModError(f"{path.name} is not a readable font file (.ttf or .otf).") from None
    clean = re.sub(r"[^\w \-]", "", str(name)).strip()
    return clean or re.sub(r"[^\w \-]", "", path.stem).strip() or "Custom Font"


def windows_fonts() -> list[tuple[str, Path]]:
    """Installed TrueType/OpenType fonts from Windows Fonts folders, deduplicated by family."""
    global _win_fonts
    if _win_fonts is not None:
        return list(_win_fonts)
    from PIL import ImageFont
    roots = [Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"]
    if local := os.environ.get("LOCALAPPDATA"):
        roots.append(Path(local) / "Microsoft" / "Windows" / "Fonts")
    chosen: dict[str, tuple[bool, str, Path]] = {}
    for root in roots:
        if not root.is_dir():
            continue
        for f in sorted([*root.glob("*.ttf"), *root.glob("*.otf"), *root.glob("*.TTF"), *root.glob("*.OTF")]):
            try:
                fam, style = ImageFont.truetype(str(f), 12).getname()[:2]
            except (OSError, ValueError):
                continue
            fam = re.sub(r"[^\w \-]", "", str(fam)).strip()
            if not fam:
                continue
            key = fam.lower()
            is_reg = str(style).strip().lower() in ("regular", "book", "normal", "roman", "")
            if key not in chosen or (is_reg and not chosen[key][0]):
                chosen[key] = (is_reg, fam, f)
    _win_fonts = sorted(((fam, p) for _r, fam, p in chosen.values()), key=lambda x: x[0].lower())
    return list(_win_fonts)


def custom_css(e: dict[str, Any], lenient: bool = False) -> str:
    """User's custom Panorama CSS from an imported .css file and/or inline rules."""
    import modkit
    parts: list[str] = []
    if rel_file := e.get("css_file"):
        try:
            parts.append(modkit.source_path(rel_file).read_text(encoding="utf-8-sig", errors="replace").strip())
        except (modkit.ModError, OSError):
            if not lenient:
                raise
    if inline := str(e.get("css") or "").strip():
        parts.append(inline)
    return "\n\n".join(p for p in parts if p)


def _rgb(value: str) -> tuple[list[float], str]:
    """(red, green, blue from 0 to 1, what follows: the transparency)"""
    h = value.strip().lstrip("#")
    return [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)], h[6:8]


def shade(value: str, base: str, new: str) -> str:
    """`value`, which stood next to `base`, next to the colour that takes its place."""
    (v, a), (b, _), (n, _) = _rgb(value), _rgb(base), _rgb(new)
    (_hv, lv, sv), (_hb, lb, sb), (hn, ln, sn) = (colorsys.rgb_to_hls(*c) for c in (v, b, n))
    light = ln * lv / lb if lv <= lb else 1 - (1 - ln) * (1 - lv) / max(1 - lb, 1e-6)
    out = colorsys.hls_to_rgb(hn, min(1, max(0, light)), min(1, sn * (min(2.0, sv / sb) if sb > 0.02 else 1)))
    return "#" + "".join(f"{round(c * 255):02x}" for c in out) + a


def color_now(game: Any, group: str) -> str:
    """The game's own colour of a group."""
    first = COLORS[group][1][0]
    return next((d[first][:7] for d in (defines(sheet(game, n)) for n in (BASE, COMMON)) if re.fullmatch(r"#[0-9a-fA-F]{6,8}", d.get(first, ""))), "#ffffff").lower()


def _redefine(text: str, new: dict[str, str]) -> str:
    return re.sub(r"(@define (\w+): )([^;]+);", lambda m: f"{m[1]}{new[m[2]]};" if m[2] in new else m[0], text)


def tinted(im: Any, color: str) -> Any:
    """The game's bar in another colour, with its light and dark kept."""
    from PIL import Image
    a = np.asarray(im.convert("RGBA")).astype(float)
    light = a[..., :3].mean(axis=2)
    out = np.array(_rgb(color)[0]) * 255 * (light / max(light.max(), 1))[..., None]
    return Image.fromarray(np.dstack([out.clip(0, 255), a[..., 3]]).round().astype(np.uint8))


def _url(vtex: str) -> str:
    return f'url("s2r://{vtex}")'


def rules(e: dict[str, Any], lenient: bool = False) -> dict[str, str]:
    """What to add at the end of each style sheet; there it wins over the game's own."""
    out: dict[str, list[str]] = {}
    corner = False

    def add(sheet_: str, select: str, **props: Any) -> None:
        out.setdefault(sheet_, []).append(select + "\n{\n" + "".join(f"\t{k.replace('_', '-')}: {v};\n" for k, v in props.items()) + "}\n")

    for key, how in (e.get("screen") or {}).items():
        if key not in PARTS:
            continue
        s, props = {**FULL, **how}, {}
        size, clear = (min(hi, max(lo, float(s[k]))) for k, (lo, hi) in LIMITS.items())
        if s["hide"]:
            props = {"visibility": "collapse", "opacity": "0"}
        else:
            if size != 1:
                if key == "health":
                    props["pre_transform_scale2d"] = f"{size:g}"
                else:
                    props["ui_scale"] = f"{size * PARTS[key].own * 100:g}%"
            if clear != 1:
                props["opacity"] = f"{clear:g}"
            if s["x"] or s["y"]:
                props["transform"] = f"translate3d( {s['x'] / PARTS[key].around:g}px, {s['y'] / PARTS[key].around:g}px, 0px )"
        if props:
            add(PARTS[key].sheet, PARTS[key].select, **props)
            if key in ("souls", "items") and not s["hide"]:
                corner = True
    if corner:
        add(HUD, "#LowerLeft", overflow="noclip")
    h = e.get("health") or {}
    bar = "#health_bar .ProgressBarLeft"
    if h.get("fill"):
        add(HEALTH, ",".join([bar, f".team1 {bar}", f".team2 {bar}", f".team1.friend {bar}", f".team2.friend {bar}", f".healthMid {bar}"]), background_color="#ffffff", background_image=_url(FILL))
    if h.get("low"):
        add(HEALTH, ",".join([f".healthLow {bar}", f".team1 .healthLow {bar}", f".team2 .healthLow {bar}", f".healthLow.team1 {bar}", f".healthLow.team2 {bar}"]), background_color="#ffffff", background_image=_url(LOW))
    if h.get("frame"):
        add(HEALTH, "#health_bar_frame,.healthLow #health_bar_frame", wash_color=h["frame"])
        add(NUMBERS, ".healthBacker", wash_color=h["frame"])
    if h.get("number"):
        add(NUMBERS, ".currentHealthLabel,.localPlayerMidHealth .currentHealthLabel", color=h["number"])
    c = e.get("cross") or {}
    if e.get("file"):
        px = round(float(c.get("size", 48)))
        add(GUN, ".gun_crosshair", background_image=_url(CROSS), background_size=f"{px}px {px}px", background_position="50% 50%", background_repeat="no-repeat")
        if c.get("only", True):
            add(GUN, ",".join(f".ability_element_gun {k}" for k in (".crosshair__pip", ".crosshair__pipborder", ".crosshair__arc", ".dot_bits", ".crosshair_center_pip")), visibility="collapse")
    if c.get("hit"):
        add(GUN, ".show_hit_marker .hit_marker", background_color=c["hit"])
    if c.get("crit"):
        add(GUN, ".show_crit_hit_marker .hit_marker", background_color=c["crit"], box_shadow=f"0px 0px 10px {c['crit']}")
    if extra := custom_css(e, lenient=lenient):
        out.setdefault(HUD, []).append(extra + "\n")
    return {k: "\n" + "\n".join(v) for k, v in out.items()}


def sheets(game: Any, e: dict[str, Any], lenient: bool = False) -> dict[str, str]:
    """The style sheets that change, whole."""
    new: dict[str, str] = {}
    for group, color in (e.get("colors") or {}).items():
        if group in COLORS:
            for n in (BASE, COMMON):
                d = defines(sheet(game, n))
                base = color_now(game, group)
                for k in COLORS[group][1]:
                    if re.fullmatch(r"#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?", d.get(k, "")):
                        new[k] = shade(d[k], base, color)
    for role, family in (e.get("fonts") or {}).items():
        if role in FONTS:
            safe = re.sub(r"[^\w \-]", "", family)
            new.update(dict.fromkeys(FONTS[role][1], f"{safe}, Noto Sans, sans-serif"))
    more = rules(e, lenient=lenient)
    out = {}
    for n in SHEETS:
        text = _start(game, e, n) if n in more or n in (BASE, COMMON) and new else ""
        made = (_redefine(text, new) if n in (BASE, COMMON) else text) + more.get(n, "")
        if text and made != text:
            out[n] = made
    return out


def touched(game: Any, e: dict[str, Any]) -> set[str]:
    """The game files it changes, and its own pictures."""
    h = e.get("health") or {}
    return {rel(n) for n in sheets(game, e)} | {v + "_c" for v, on in ((FILL, h.get("fill")), (LOW, h.get("low")), (CROSS, e.get("file"))) if on}


def build(game: Any, e: dict[str, Any], cc: Any) -> dict[str, bytes]:
    import modkit
    todo = []
    for n, text in sheets(game, e).items():
        f = cc.content / rel(n)[:-2]
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
        todo.append(rel(n)[:-2])
    out = cc.run(todo) if todo else {}
    h, bar = e.get("health") or {}, e.get("bar") or {}
    info = game.texture_info(GAME_FILL) if h.get("fill") or h.get("low") else {}
    for key, path in (("fill", FILL), ("low", LOW)):
        if h.get(key):
            out.update(modkit.compile_picture(cc, path, health_bar(game, h[key], bar), info))
    if e.get("file"):
        out.update(modkit.compile_picture(cc, CROSS, crosshair(modkit.open_picture(modkit.source_path(e["file"]))), {"format": "BGRA8888", "mips": 1}))
    return {k: v for k, v in out.items() if k in {rel(n) for n in (HUD, HEALTH, NUMBERS, GUN, GOLD, BASE, COMMON)} or k.startswith("panorama/images/dms_hud/")}


def health_bar(game: Any, color: str, bar: dict[str, Any]) -> Any:
    """The bar's picture in a colour; bar: what the user made of the picture itself."""
    from PIL import Image

    import modkit
    info = game.texture_info(GAME_FILL)
    im = modkit.own_picture(bar["file"], GAME_FILL, info["w"], info["h"]) if bar.get("file") else modkit.open_picture(game.texture_png(GAME_FILL))
    if bar.get("color"):
        im = Image.fromarray(modkit.recolor(np.asarray(im.convert("RGBA")), bar["color"]))
    return tinted(im, color)


def crosshair(im: Any) -> Any:
    """Square, with its middle in the middle."""
    from PIL import Image
    im = im.convert("RGBA")
    side = max(im.size)
    out = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    out.paste(im, ((side - im.width) // 2, (side - im.height) // 2))
    return out.resize((256, 256), Image.Resampling.LANCZOS)


def detail(e: dict[str, Any]) -> str:
    """What it changes, in a few words."""
    bits = [PARTS[k].name.lower() for k in e.get("screen") or {} if k in PARTS]
    if e.get("health") and "health bar" not in bits:
        bits.insert(0, "health bar")
    bits += (
        ["crosshair"] * bool(e.get("file") or e.get("cross"))
        + ["colours"] * bool(e.get("colors"))
        + ["fonts"] * bool(e.get("fonts") or e.get("font_files"))
        + ["custom CSS"] * bool(e.get("css") or e.get("css_file"))
    )
    return ", ".join(bits)


def project_fonts(project: dict[str, Any]) -> list[tuple[str, str, Path]]:
    """Enabled imported fonts in a project: (family, dms_filename, source_path)."""
    import modkit
    out: list[tuple[str, str, Path]] = []
    seen: set[str] = set()
    for e in project.get("edits") or []:
        if e.get("type") != "hud" or not e.get("on", True):
            continue
        for family, rel_path in (e.get("font_files") or {}).items():
            if not rel_path:
                continue
            src = modkit.source_path(rel_path)
            dst = f"dms_{src.name}"
            if dst not in seen:
                seen.add(dst)
                out.append((str(family), dst, src))
    return out


def _font_state_path(folder: Path) -> Path:
    return folder / FONT_STATE


def _load_font_state(folder: Path) -> dict[str, Any]:
    p = _font_state_path(folder)
    if p.exists():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                return {"installed": dict(d.get("installed") or {}), "trial": list(d.get("trial") or []), "managed": list(d.get("managed") or [])}
        except (OSError, ValueError, TypeError):
            pass
    return {"installed": {}, "trial": [], "managed": []}


def _sync_fonts(folder: Path, state: dict[str, Any], sources: dict[str, Path]) -> list[str]:
    import shutil
    want = sorted({fn for files in (state.get("installed") or {}).values() for fn in files} | set(state.get("trial") or []))
    prev = sorted(set(state.get("managed") or []))
    if want:
        folder.mkdir(parents=True, exist_ok=True)
    for fn in want:
        if fn in sources and sources[fn].is_file():
            dst = folder / fn
            tmp = dst.with_suffix(dst.suffix + ".tmp")
            try:
                shutil.copy2(sources[fn], tmp)
                os.replace(tmp, dst)
            finally:
                tmp.unlink(missing_ok=True)
    for fn in prev:
        if fn not in want and fn.startswith("dms_"):
            (folder / fn).unlink(missing_ok=True)
    fc = folder / "fonts.conf"
    if fc.exists():
        bak = folder / "fonts.conf.dms_bak"
        if want and not bak.exists():
            shutil.copy2(fc, bak)
        text = fc.read_text(encoding="utf-8", errors="replace")
        cleaned = re.sub(rf"\r?\n?[ \t]*{re.escape(FONT_MARK_START)}.*?{re.escape(FONT_MARK_END)}[ \t]*", "", text, flags=re.S)
        if want:
            block = f"\n\t{FONT_MARK_START}\n" + "".join(f"\t<fontpattern>{xml_escape(Path(fn).stem)}</fontpattern>\n" for fn in want) + f"\t{FONT_MARK_END}"
            matches = list(re.finditer(r"</fontpattern>", cleaned))
            if matches:
                pos = matches[-1].end()
                new_text = cleaned[:pos] + block + cleaned[pos:]
            elif "</fontconfig>" in cleaned:
                pos = cleaned.rfind("</fontconfig>")
                new_text = cleaned[:pos] + block + "\n" + cleaned[pos:]
            else:
                new_text = cleaned + block
        else:
            new_text = cleaned
        if new_text != text:
            tmp = fc.with_suffix(".conf.tmp")
            try:
                tmp.write_text(new_text, encoding="utf-8")
                os.replace(tmp, fc)
            finally:
                tmp.unlink(missing_ok=True)
    st_path = _font_state_path(folder)
    if want:
        tmp = st_path.with_suffix(".json.tmp")
        try:
            tmp.write_text(json.dumps({"installed": state["installed"], "trial": state["trial"], "managed": want}, indent=2), encoding="utf-8")
            os.replace(tmp, st_path)
        finally:
            tmp.unlink(missing_ok=True)
    else:
        st_path.unlink(missing_ok=True)
    return want


def install_fonts(game: Any, project: dict[str, Any], *, keep: bool = False, trial: bool = False, log: Any = None) -> list[str]:
    """Install custom fonts into Deadlock's panorama/fonts and register them in fonts.conf."""
    folder = game.dir / "panorama" / "fonts"
    fonts = project_fonts(project)
    names = [dst for _, dst, _ in fonts]
    sources = {dst: src for _, dst, src in fonts}
    if not names and not _font_state_path(folder).exists():
        return []
    state = _load_font_state(folder)
    pid = str(project.get("id") or "default")
    if trial:
        state["trial"] = names
    elif keep:
        if names:
            state["installed"][pid] = names
        else:
            state["installed"].pop(pid, None)
    else:
        state["installed"] = {pid: names} if names else {}
    _sync_fonts(folder, state, sources)
    if names and log:
        log(f"Installed {len(names)} custom font(s) into {folder}.")
    return names


def remove_fonts(game: Any, *, only: dict[str, Any] | None = None, trial_only: bool = False) -> bool:
    """Remove studio-installed fonts from Deadlock's panorama/fonts and fonts.conf."""
    folder = game.dir / "panorama" / "fonts"
    if not _font_state_path(folder).exists():
        return False
    state = _load_font_state(folder)
    if trial_only:
        state["trial"] = []
    elif only is not None:
        state["installed"].pop(str(only.get("id") or "default"), None)
    else:
        state["installed"] = {}
    _sync_fonts(folder, state, {})
    return True


def font_readme(project: dict[str, Any]) -> str:
    """Instructions for installing bundled custom fonts from a shared mod zip."""
    fonts = project_fonts(project)
    if not fonts:
        return ""
    files = "\n".join(f"   - {dst} ({fam})" for fam, dst, _ in fonts)
    patterns = "\n".join(f"   <fontpattern>{xml_escape(Path(dst).stem)}</fontpattern>" for _, dst, _ in fonts)
    return (
        "\nCustom fonts\n"
        "1. Copy all files from the fonts\\ folder into:\n"
        "   Deadlock\\game\\citadel\\panorama\\fonts\n"
        f"{files}\n"
        "2. Open Deadlock\\game\\citadel\\panorama\\fonts\\fonts.conf in a text editor\n"
        "   and add these lines near the other <fontpattern> entries:\n"
        f"{patterns}\n"
    )
