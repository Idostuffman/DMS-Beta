"""Reading mod files (.vpk), also in several pieces."""

from __future__ import annotations

import re
from pathlib import Path
import extract_abrams_skel
from kit_base import ModError


def read_vpk(path: Path) -> dict[str, bytes]:
    try:
        off, idx = extract_abrams_skel.read_vpk_index(path)
    except Exception:
        raise ModError(f"{path.name} is not a mod VPK.") from None
    check_whole(path, off, idx)
    out, by = {}, {}
    for rel, (a, o, n, pre) in idx.items():
        by.setdefault(a, []).append((o, n, pre, rel))
    for a, rows in by.items():
        with _piece(path, a).open("rb") as f:
            for o, n, pre, rel in rows:
                f.seek(o + (off if a == 0x7FFF else 0))
                out[rel] = pre + f.read(n)
    return {rel: out[rel] for rel in idx}


def _piece(vpk: Path, number: int) -> Path:
    """The file that holds the data: the mod itself, or one of the pieces beside it."""
    return vpk if number == 0x7FFF else vpk.with_name(re.sub(r"_dir\.vpk$", "", vpk.name, flags=re.I) + f"_{number:03d}.vpk")


def check_whole(vpk: Path, offset: int = -1, idx: dict[str, tuple[int, int, int, bytes]] | None = None) -> None:
    """Stops when data of a mod is missing."""
    if idx is None:
        try:
            offset, idx = extract_abrams_skel.read_vpk_index(vpk)
        except Exception:
            raise ModError(f"{vpk.name} is not a mod VPK.") from None
    ends: dict[int, int] = {}
    for a, o, n, _pre in idx.values():
        ends[a] = max(ends.get(a, 0), o + n + (offset if a == 0x7FFF else 0) if n else 0)
    for a, end in sorted(ends.items()):
        p = _piece(vpk, a)
        if end and not p.exists():
            raise ModError(f"This mod comes in several pieces, and {p.name} is missing. Put all of its files into the same folder, then pick {vpk.name} again.")
        if end and p.stat().st_size < end:
            raise ModError(f"{p.name} is cut off, probably by an interrupted download. Download it again.")


def vpk_files(path: Path) -> set[str]:
    try:
        return set(extract_abrams_skel.read_vpk_index(path)[1])
    except Exception:
        raise ModError(f"{path.name} is not a mod VPK.") from None


def _mod_file(vpk: Path, offset: int, entry: tuple[int, int, int, bytes]) -> bytes:
    part, at, size, first = entry
    if not size:
        return bytes(first)
    with _piece(vpk, part).open("rb") as f:
        f.seek(at + (offset if part == 0x7FFF else 0))
        return bytes(first) + f.read(size)


def mod_parts(p: Path) -> list[Path]:
    """A mod's index and, when it is in several pieces, the others."""
    stem = re.escape(re.sub(r"_dir\.vpk$", "", p.name, flags=re.I))
    return [p, *sorted(x for x in p.parent.glob("*.vpk") if re.fullmatch(stem + r"_\d{3}\.vpk", x.name, re.I))]
