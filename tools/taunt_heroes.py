"""Which heroes a taunt is for, and which taunt each of them has on the Cosmetic key."""

from __future__ import annotations

from typing import Any, Iterable

ABRAMS = "hero_atlas"
ALL = "all"

OWN_BODY = {"hero_baba": "Baba is built in another way than the other heroes, so only a taunt made on Baba fits."}


def made_on(t: dict[str, Any]) -> str:
    return str(t.get("hero") or ABRAMS)


def wanted(t: dict[str, Any]) -> list[str] | str:
    """The ids the user chose, or "all"."""
    w = t.get("heroes")
    return ALL if w == ALL else [str(h) for h in w] if isinstance(w, list) else [made_on(t)]


def why_not(t: dict[str, Any], hero: str) -> str:
    """Why this taunt can't be for that hero, in words for the user. "" when it can."""
    made = made_on(t)
    own = t.get("source_type", "studio_3d") in ("studio_3d", "pose_creator") and made == hero
    if hero in OWN_BODY and not own:
        return OWN_BODY[hero]
    if made in OWN_BODY and made != hero:
        return "This taunt was made on a hero who is built in another way. It does not fit anybody else."
    if str(t.get("import_anim_path") or "").lower().endswith(".dmx") and t.get("source_type") == "import_file" and made != hero:
        return "This taunt comes from a DMX file, which only fits the hero it was made for."
    return ""


def is_for(t: dict[str, Any], hero: str) -> bool:
    w = wanted(t)
    return (w == ALL or hero in w) and not why_not(t, hero)


def heroes_of(t: dict[str, Any], heroes: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Those of the game's heroes that get the taunt. Ones the game doesn't have (any more) are skipped."""
    return [h for h in heroes if not h.get("of") and is_for(t, h["id"])]


def unknown(t: dict[str, Any], heroes: Iterable[dict[str, Any]]) -> list[str]:
    w, have = wanted(t), {h["id"] for h in heroes}
    return [] if w == ALL else [h for h in w if h not in have]


def and_words(names: list[str]) -> str:
    """Every name, with "and" before the last one."""
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def text(t: dict[str, Any], heroes: list[dict[str, Any]]) -> str:
    """"For Abrams, Haze and Billy", with everybody's name."""
    names = [h["name"] for h in heroes_of(t, heroes)]
    if wanted(t) == ALL and len(names) > 1:
        but = [h["name"] for h in heroes if not h.get("of") and why_not(t, h["id"])]
        return "For all heroes" + (f" except {and_words(but)}" if but else "")
    return f"For {and_words(names)}" if names else "For no hero yet"


def of_hero(manifest: dict[str, Any], hero: str) -> list[dict[str, Any]]:
    return [t for t in manifest.get("taunts") or [] if is_for(t, hero)]


def equipped(manifest: dict[str, Any], hero: str = ABRAMS) -> str:
    """Id of the taunt on this hero's Cosmetic key: the one chosen for them, else the one older versions kept for everybody, else their first."""
    ids = [t["id"] for t in of_hero(manifest, hero)]
    for tid in ((manifest.get("equipped_by_hero") or {}).get(hero), manifest.get("equipped")):
        if tid in ids:
            return tid
    return ids[0] if ids else ""


def equip(manifest: dict[str, Any], hero: str, tid: str) -> None:
    manifest["equipped_by_hero"] = {**(manifest.get("equipped_by_hero") or {}), hero: tid}


def camera(t: dict[str, Any], hero: str = "", usual: float = 75.0) -> float:
    """How far the camera moves away. "per_hero" may hold another distance for one hero."""
    own = ((t.get("per_hero") or {}).get(hero) or {}).get("camera_distance")
    return float(t.get("camera_distance", usual) if own is None else own)


def seconds(t: dict[str, Any]) -> float:
    return max(0.5, float(t.get("duration", 5.0)))
