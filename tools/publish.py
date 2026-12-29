"""What goes with a mod when it is put on a mod site: a description, whose work is in it, and a folder with all of it."""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

import dmm
import modkit
import other_games
from modkit import ModError
from tools import taunt_heroes
from tools import taunt_studio_pipeline as pipe

WORDS = {"material": "New look", "model": "Changed model", "animation": "New animation", "sound": "New sound", "soundevent": "New sound", "image": "New picture", "effect": "Changed effect",
         "file": "Other game file", "vpk": "Another mod inside", "hud": "Menus and HUD", "world": "Map and Hideout"}


def _on(project: dict[str, Any]) -> list[dict[str, Any]]:
    return [e for v in modkit.versions(project) for e in v["edits"] if e.get("on", True)]


def draft(project: dict[str, Any], heroes: dict[str, str]) -> str:
    """The beginning of a description: what the mod changes, as a list."""
    rows: dict[str, list[str]] = {}
    worn: dict[str, list[str]] = {}
    swings: set[str] = set()
    for e in _on(project):
        name = e.get("label") or Path(e.get("path") or e.get("file", "")).name.split(".")[0]
        if e["type"] == "model":
            name = heroes.get(e.get("hero", ""), name)
            swings |= {name} if any(p.get("swing") and not p.get("hide") for p in e.get("parts") or [] if p.get("on", True)) else set()
            worn.setdefault(name, []).extend(p["name"] for p in e.get("parts", []) if p.get("on", True) and (p.get("model") or {}).get("spot"))
        if e["type"] in ("hud", "world"):
            import hud
            import world
            name = (hud if e["type"] == "hud" else world).detail(e)
        rows.setdefault(WORDS[e["type"]], []).append(name)
    who = list(dict.fromkeys(heroes[e["hero"]] for e in _on(project) if e.get("hero") in heroes))
    out = [f"{project['name']} for {modkit.in_words(who)}." if who else f"{project['name']}, a mod for Deadlock.", ""]
    if rows:
        out.append("What it changes")
        for word, names in rows.items():
            names = list(dict.fromkeys(names))
            if word == WORDS["model"]:
                names = [n + " with cloth that swings" * (n in swings) + (f" ({', '.join(dict.fromkeys(w))})" if (w := worn.get(n)) else "") for n in names]
            out.append(f"- {word}: " + (", ".join(names) if len(names) < 9 else f"{', '.join(names[:8])} and {len(names) - 8} more"))
    if project.get("include_taunts"):
        have = [h for h in heroes if any(taunt_heroes.is_for(t, h) for t in pipe.load_manifest().get("taunts") or [])]
        names = list(dict.fromkeys(heroes[h] for h in have if not h.endswith("_c")))
        many = len(names) > 8
        out.append("- Taunts of my own" + (f" for {len(names)} heroes" if many else f" for {taunt_heroes.and_words(names)}" if names else ""))
    named = [v["name"] for v in project.get("versions") or []]
    if len(named) > 1:
        out += ["", f"It comes in {len(named)} versions: {', '.join(named)}. Install one of them."]
    return "\n".join(out)


def others_work(project: dict[str, Any]) -> list[str]:
    """Things in the mod that somebody else made, in words to act on."""
    out = [f"\"{e.get('label') or Path(e['file']).stem}\" is a whole mod. If you didn't make it, ask its maker first and name them in the credits." for e in _on(project) if e["type"] == "vpk"]
    for game, names in from_games(project).items():
        out.append(f"This mod has {len(names)} thing{'s' * (len(names) > 1)} from {game} in it: {', '.join(names)}. Their makers own them. The text for the mod's page says where they are from. "
                   "Some mod sites don't take things from other games, so read their rules.")
    return list(dict.fromkeys(out))


def from_games(project: dict[str, Any]) -> dict[str, list[str]]:
    """{game: its things in this mod}, without what is hidden or switched off."""
    return other_games.used([{**e, "parts": [p for p in e.get("parts") or [] if p.get("on", True)]} for e in _on(project) if e["type"] != "vpk"])


def missing(project: dict[str, Any]) -> list[str]:
    p = project.get("publish") or {}
    return [text for text, there in (("a picture", any(modkit.import_path(f).is_file() for f in p.get("pictures", []))), ("a description", (p.get("text") or "").strip()), ("your name", (project.get("author") or "").strip())) if not there]


def page(project: dict[str, Any]) -> str:
    """The text for the mod's page."""
    p = project.get("publish") or {}
    out = [(p.get("text") or "").strip()]
    if (p.get("credits") or "").strip():
        out += ["", "Credits", p["credits"].strip()]
    if games := from_games(project):
        out += ["", *(f"From {game}, owned by its makers: {', '.join(names)}" for game, names in games.items())]
    out += ["", "How to install", f"With Deadlock Mod Manager: {dmm.ADD}, then choose the zip. Without it: the README in the zip explains it step by step.",
            "", "Only you see this mod. Other players see the game as it is.", dmm.RISK]
    return "\n".join(out).strip() + "\n"


def folder_name(project: dict[str, Any]) -> str:
    name = " ".join(re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", project["name"]).split()).strip(" .") or "My Mod"
    return f"{name} {re.sub(r'[^0-9A-Za-z.]+', '-', (project.get('publish') or {}).get('version') or '1.0').strip('.-') or '1.0'}"


def file_name(project: dict[str, Any]) -> str:
    """For a zip: the name and, once one was set, the version."""
    v = re.sub(r"[^0-9A-Za-z.]+", "-", (project.get("publish") or {}).get("version") or "").strip(".-")
    return modkit.file_name(project["name"]) + (f" {v}" if v else "")


def write(project: dict[str, Any], out: Path) -> list[Path]:
    """Description and pictures. The zips are put there by the build."""
    p, done = project.get("publish") or {}, []
    try:
        out.mkdir(parents=True, exist_ok=True)
        if (out / "Description.txt").exists():
            for old in out.iterdir():
                if re.fullmatch(r"(Cover|Picture \d+)\.(png|jpe?g|webp|bmp)", old.name, re.I):
                    old.unlink()
        (out / "Description.txt").write_text(page(project), encoding="utf-8", newline="\r\n")
        done.append(out / "Description.txt")
        n = 0
        for f in p.get("pictures", []):
            src = modkit.import_path(f)
            if src.is_file():
                n += 1
                done.append(Path(shutil.copy2(src, out / (f"Cover{src.suffix}" if n == 1 else f"Picture {n}{src.suffix}"))))
    except OSError as exc:
        raise ModError(f"The folder {out} could not be written.\n({exc})") from None
    return done
