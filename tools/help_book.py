"""The built-in help: pages, problems, words and error texts (help/*.json), the search over them, and the report to pass on. Works offline."""

from __future__ import annotations

import functools
import getpass
import json
import os
import platform
import re
import time
import traceback
from pathlib import Path
from typing import Any, NamedTuple

from tools import places

FOLDER = places.PROGRAM / "help"
SMALL = {"a", "an", "the", "my", "is", "are", "in", "on", "of", "to", "it", "i", "and", "does", "do", "not", "with", "for", "from", "when", "t", "s", "doesn", "don", "can", "won", "isn"}
last_error: tuple[float, str] = (0.0, "")


class Words(NamedTuple):
    what: str
    then: str
    problem: str


@functools.cache
def _data(name: str) -> Any:
    return json.loads((FOLDER / f"{name}.json").read_text(encoding="utf-8"))


def pages() -> dict[str, dict[str, Any]]:
    return _data("pages")


def problems() -> dict[str, dict[str, Any]]:
    return {p["id"]: p for p in _data("problems")}


def words() -> list[dict[str, Any]]:
    return _data("words")


def topics() -> dict[str, dict[str, Any]]:
    return {t["id"]: t for t in _data("topics")}


def _tokens(text: str) -> list[str]:
    out = []
    for w in re.findall(r"[a-z0-9]+", text.lower().replace("n't", "nt")):
        if w in SMALL:
            continue
        for end in ("ing", "es", "ed", "s"):
            if w.endswith(end) and len(w) - len(end) >= 3:
                w = w[:-len(end)]
                break
        out.append(w)
    return out


def search(text: str) -> list[tuple[str, str]]:
    """[("problem" or "page" or "word", its id)] for what somebody sees, the best first."""
    want, low = _tokens(text), " ".join(text.lower().split())
    if not low:
        return []
    found: list[tuple[float, str, str]] = []

    def score(phrases: list[str]) -> float:
        best = 0.0
        for p in phrases:
            have = _tokens(p)
            hit = sum(1 for w in want if any(h == w or len(w) >= 3 and h.startswith(w) for h in have))
            best = max(best, (hit / len(want) if want else 0) + (hit / len(have) if have else 0) * 0.5 + (1 if len(low) >= 3 and low in p.lower() else 0))
        return best
    for id_, p in problems().items():
        found.append((score([p["title"], *p["symptoms"]]) + 0.2, "problem", id_))
    for id_, t in topics().items():
        found.append((score([t["title"], *t["also"]]) + 0.1, "topic", id_))
    for key, p in pages().items():
        found.append((score([p["title"]]), "page", key))
    for w in words():
        found.append((score([w["word"], *w["also"]]), "word", w["word"]))
    return [(kind, id_) for s, kind, id_ in sorted(found, key=lambda f: -f[0]) if s >= 0.7][:12]


def explain(text: str) -> str:
    """The words of the list that are in a text, with what they mean."""
    return "\n".join(f"{w['word'].upper() if len(w['word']) < 5 else w['word'].capitalize()}: {w['text']}" for w in words() if re.search(rf"\b({'|'.join(map(re.escape, w['also']))})\b", text, re.I))


def for_error(exc: BaseException) -> Words | None:
    """Plain words for an error that was not written for the user; None when the studio doesn't know it."""
    if isinstance(exc, FileNotFoundError):
        said = "FileNotFoundError"
    else:
        said = f"{type(exc).__name__}: {exc}"
    for e in _data("errors"):
        if re.search(e["match"], said, re.I):
            name = Path(str(getattr(exc, "filename", None) or "")).name
            return Words(e["what"] + (f"\nIt is about \"{name}\"." if name else ""), e["then"], e["problem"])
    return None


def problem_of(text: str) -> str:
    """The help page about a message of the studio itself."""
    return next((id_ for id_, p in problems().items() if p.get("says") and re.search(p["says"], text, re.I)), "")


def remember(exc: BaseException | str) -> None:
    global last_error
    last_error = time.time(), exc if isinstance(exc, str) else "".join(traceback.format_exception(exc)) if not isinstance(exc, RuntimeError) else str(exc)


SEP = r"[\\/]+"
START = r"(?:<home>[\\/]+|(?<![A-Za-z0-9])[A-Za-z]:[\\/]+|(?<![:\w\\/<>])(?:\\\\|//)[\\/]*(?=[\w.$-]+[\\/]))"
PIECE = r"(?:(?!(?<![A-Za-z0-9])[A-Za-z]:[\\/]|\\\\\\\\|<home>)[^\\/\n\"<>|:*?])+"
PRIVATE = re.compile(rf"{START}(?P<way>(?:{PIECE}{SEP})*)(?P<last>{PIECE})?")
FILE = re.compile(r".*?\.[A-Za-z0-9_]{1,10}(?=$|[\s'),;\]!]|\.(?:\s|$))")


def _hide(m: re.Match[str]) -> str:
    """Keeps the file's own name; every folder goes, also one at the end, even when that takes some words behind it along."""
    last = m["last"] or ""
    people = re.search(r"(?:^|[\\/])(?:users|home|benutzer)[\\/]+$", m["way"], re.I)
    keep = None if people else FILE.match(last)
    return ("<home>/" if m[0].startswith("<home>") else "<folder>/") + (last if keep else "")


def folders(manifest: dict[str, Any]) -> dict[str, str]:
    """{where a program is: what the report calls it}."""
    m = manifest.get("paths") or {}
    return {str(m[k]): called for k, called in (("deadlock_citadel_dir", "<deadlock>"), ("csdk_root_dir", "<csdk>"), ("tf2_dir", "<tf2>")) if m.get(k)}


def scrub(text: str, known: dict[str, str] | None = None) -> str:
    """Without the user's name, their computer's name, addresses and private folders. `known`: {folder: what to call it}."""
    every = {str(places.HOME): "<studio>", str(places.PROGRAM): "<studio>", **(known or {}), str(Path.home()): "<home>"}
    for path, called in sorted(every.items(), key=lambda k: -len(k[0])):
        if len(path) > 3:
            whole = SEP.join(map(re.escape, re.split(SEP, path.rstrip("\\/"))))
            text = re.sub(whole + r"(?=[\\/\"'<>|:*?,;)\]]|\.?\s*$|\.\s)", lambda _m, c=called: c, text, flags=re.I | re.M)
    text = PRIVATE.sub(_hide, text)
    text = re.sub(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", "<address>", text)
    try:
        user = getpass.getuser()
    except (OSError, KeyError, ImportError):
        user = ""
    for name, called in ((user, "<user>"), (Path.home().name, "<user>"), (os.environ.get("USERNAME", ""), "<user>"), (os.environ.get("COMPUTERNAME", ""), "<computer>")):
        if len(name) >= 3:
            text = re.sub(rf"(?<![^\W_]){re.escape(name)}(?![^\W_])", called, text, flags=re.I)
    return text


def _end(text: str, most: int) -> str:
    """The last lines, always whole ones."""
    return text if len(text) <= most else text[-most:].partition("\n")[2] or text[-most:]


def report(about: Any, version: str, log: str = "", found: list[tuple[str, Any]] | None = None) -> str:
    """What a helper needs to know. `about` is a doctor.About, `found` what its checks said."""
    from tools import setup_check
    m = about.manifest.get("paths") or {}
    known = folders(about.manifest)
    try:
        game = about.game.version() if about.game else "not found"
    except (RuntimeError, OSError, ValueError):
        game = "unknown"
    blender = "not set up"
    if exe := m.get("blender_exe"):
        try:
            blender = ".".join(map(str, setup_check.blender_version(exe) or ())) or "unknown"
        except (RuntimeError, OSError, ValueError):
            blender = "unknown"
    import dmm
    import modkit
    p = about.project or {}
    out = ["Deadlock Modding Studio: help report", "", f"Studio {version}, Deadlock {game}, Blender {blender}, Windows {platform.version()}",
           f"{dmm.NAME}: {'installed' if dmm.installed() else 'not installed'}", "", f"Changes in this mod ({len(p.get('edits') or [])}{', and taunts' * bool(p.get('include_taunts'))}):"]
    for e in p.get("edits") or []:
        files = sorted({Path(str(f)).name for f in [e.get("file"), *(e.get("textures") or {}).values(), *((x.get("model") or {}).get("file") for x in e.get("parts") or [])] if f})
        out.append(f"- {modkit.describe(e, None)}{'' if e.get('on', True) else ' (off)'}" + (f": {', '.join(files)}" if files else ""))
    if found:
        out += ["", "What the studio checked:", *(f"- [{r.state}] {r.text}" for _k, r in found)]
    if last_error[1]:
        out += ["", f"Last problem ({time.strftime('%H:%M', time.localtime(last_error[0]))}):", _end(scrub(last_error[1], known).strip(), 4000)]
    if log.strip():
        lines = log.strip().splitlines()
        out += ["", f"End of the compiler's log ({len(lines)} lines in all):", *lines[-60:]]
    return scrub("\n".join(out), known)
