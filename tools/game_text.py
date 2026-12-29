"""Deadlock localization (`resource/localization/*.txt`) parser, catalog, and builder."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

CATEGORIES = (
    ("hero", "Selected Hero"),
    ("loading", "Loading Screens & Lore"),
    ("menu", "Main Menu & UI"),
    ("items", "Items & Shop"),
    ("all", "All Game Text"),
)

_TOKEN_LINE = re.compile(r'^([ \t]*"((?:[^"\\]|\\.)+)"[ \t]+)"((?:[^"\\]|\\.)*)"(.*)$')
_HERO_ABILITIES_CACHE: dict[str, set[str]] = {}


def _read_loc(path: Path) -> str:
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    return raw.decode("utf-8-sig", errors="replace")


def _unescape(s: str) -> str:
    return s.replace('\\"', '"').replace("\\n", "\n").replace("\\t", "\t").replace("\\\\", "\\")


def _escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\r\n", "\n").replace("\n", "\\n").replace("\t", "\\t")


def languages(game: Any) -> list[str]:
    """Available localization languages in `game.dir/resource/localization`."""
    root = game.dir / "resource" / "localization"
    if not root.is_dir():
        return ["english"]
    found = set()
    for p in root.glob("citadel_main/citadel_main_*.txt"):
        lang = p.stem.removeprefix("citadel_main_")
        if lang:
            found.add(lang)
    ordered = sorted(found - {"english"})
    return ["english", *ordered] if "english" in found or not ordered else ordered


def files_for(game: Any, lang: str = "english", include_vo: bool = False) -> list[str]:
    """Relative posix paths of localization files for `lang`."""
    root = game.dir / "resource" / "localization"
    if not root.is_dir():
        return []
    out = []
    suffix = f"_{lang}.txt"
    for p in sorted(root.rglob(f"*{suffix}")):
        if not include_vo and "generated_vo" in p.name.lower():
            continue
        out.append(p.relative_to(game.dir).as_posix())
    return out


def parse_tokens(text: str) -> list[tuple[str, str]]:
    """Return `[(token_key, unescaped_value), ...]` from a Source 2 localization file."""
    out: list[tuple[str, str]] = []
    in_tokens = False
    depth = 0
    for ln in text.splitlines():
        s = ln.strip()
        if not s or s.startswith("//"):
            continue
        if not in_tokens:
            if s.lower() == '"tokens"':
                in_tokens = True
            continue
        if s == "{":
            depth += 1
            continue
        if s == "}":
            depth -= 1
            if depth <= 0:
                break
            continue
        if depth == 1 and (m := _TOKEN_LINE.match(ln)):
            key = _unescape(m[2])
            if not key.startswith("["):
                out.append((key, _unescape(m[3])))
    return out


def apply_changes(original_text: str, changes: dict[str, str]) -> str:
    """Patch only `changes` token values in place, preserving comments, order, and escaping."""
    if not changes:
        return original_text
    left = dict(changes)
    lines = original_text.splitlines(keepends=True)
    out: list[str] = []
    in_tokens = False
    depth = 0
    inserted = False
    for ln in lines:
        s = ln.strip()
        if not in_tokens:
            if s.lower() == '"tokens"':
                in_tokens = True
            out.append(ln)
            continue
        if s == "{":
            depth += 1
            out.append(ln)
            continue
        if s == "}":
            if depth == 1 and left and not inserted:
                for k, v in left.items():
                    out.append(f'\t\t"{_escape(k)}"\t\t"{_escape(v)}"\n')
                left.clear()
                inserted = True
            depth -= 1
            if depth <= 0:
                in_tokens = False
            out.append(ln)
            continue
        if depth == 1 and (m := _TOKEN_LINE.match(ln.rstrip("\r\n"))):
            key = _unescape(m[2])
            if key in left:
                nl = "\r\n" if ln.endswith("\r\n") else "\n" if ln.endswith("\n") else ""
                val_esc = _escape(left.pop(key))
                out.append(f'{m[1]}"{val_esc}"{m[4]}{nl}')
                continue
        out.append(ln)
    return "".join(out)


def _hero_abilities(game: Any, hero_id: str) -> set[str]:
    cache_key = f"{game.stamp}:{hero_id}"
    if cache_key in _HERO_ABILITIES_CACHE:
        return _HERO_ABILITIES_CACHE[cache_key]
    out: set[str] = set()
    if "scripts/heroes.vdata_c" in game.files:
        f = next(iter(game.decompile("scripts/heroes.vdata_c").rglob("*.vdata")), None)
        if f:
            txt = f.read_text(encoding="utf-8", errors="replace")
            m = re.search(rf"^\t{re.escape(hero_id)}\s*=\s*\n?\t\{{", txt, re.M)
            if m:
                chunk = txt[m.end():m.end() + 5000]
                bm = re.search(r"m_mapBoundAbilities\s*=\s*\{([^}]*)\}", chunk, re.S)
                if bm:
                    out = {x.lower() for x in re.findall(r'"([^"]+)"', bm[1])}
    _HERO_ABILITIES_CACHE[cache_key] = out
    return out


def _friendly_label(key: str, val: str) -> str:
    clean = re.sub(r"<[^>]+>|\{[^}]+\}", "", val).replace("\n", " ").strip()
    if len(clean) > 58:
        clean = clean[:55] + "..."
    return f"{key}  —  {clean}" if clean else key


def catalog(game: Any, lang: str = "english", hero: dict[str, Any] | None = None, category: str = "hero",
            include_vo: bool = False) -> list[dict[str, str]]:
    """Return `[{"file", "token", "original", "label"}, ...]` for the requested category."""
    all_files = files_for(game, lang, include_vo=include_vo and category == "all")
    if category == "hero":
        wanted = [f for f in all_files if any(x in f for x in ("citadel_heroes", "citadel_gc_hero_names", "citadel_main"))]
        slug = (hero or {}).get("id", "").lower()
        short = slug.removeprefix("hero_")
        hname = re.sub(r"\W+", "", ((hero or {}).get("name") or "")).lower()
        abilities = _hero_abilities(game, (hero or {}).get("id", "")) if slug else set()
    elif category == "loading":
        wanted = [f for f in all_files if any(x in f for x in ("citadel_main", "citadel_heroes"))]
    elif category == "menu":
        wanted = [f for f in all_files if any(x in f for x in ("citadel_main", "citadel_gc_", "citadel_patch_notes"))]
    elif category == "items":
        wanted = [f for f in all_files if any(x in f for x in ("citadel_gc_mod_names", "citadel_mods", "citadel_attributes", "items_"))]
    else:
        wanted = all_files

    rows: list[dict[str, str]] = []
    for rel in wanted:
        p = game.dir / rel
        if not p.is_file():
            continue
        for key, val in parse_tokens(_read_loc(p)):
            kl = key.lower()
            if category == "hero":
                if not slug:
                    continue
                hit = (
                    slug in kl
                    or f"_{short}_" in kl
                    or kl.endswith(f"_{short}")
                    or (hname and f"citadel_{hname}_" in kl)
                    or any(ab in kl for ab in abilities)
                )
                if not hit:
                    continue
            elif category == "loading":
                if not any(k in kl for k in ("loading", "loadscreen", "prewarm", "_lore", "_playstyle", "_role", "tip_")):
                    continue
            elif category == "menu":
                if not any(k in kl for k in ("dashboard", "mainmenu", "play_", "roster", "settings", "hero_select", "citadel_menu", "party", "matchmaking", "shop_")):
                    continue
            rows.append({"file": rel, "token": key, "original": val, "label": _friendly_label(key, val)})
    return rows


def build(game: Any, e: dict[str, Any]) -> dict[str, bytes]:
    """Compile one `text` edit into `{rel_path: utf8_bom_bytes}`."""
    from modkit import ModError
    rel = e["path"]
    p = game.dir / rel
    if not p.is_file():
        raise ModError(f"The game no longer has the text file {rel}.")
    patched = apply_changes(_read_loc(p), {str(k): str(v) for k, v in (e.get("changes") or {}).items()})
    return {rel: patched.encode("utf-8-sig")}


def touched(game: Any, e: dict[str, Any]) -> set[str]:
    return {e["path"]} if e.get("changes") else set()


def detail(e: dict[str, Any]) -> str:
    n = len(e.get("changes") or {})
    return f"{n} text line{'s' if n != 1 else ''}"
