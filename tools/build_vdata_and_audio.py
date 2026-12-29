"""Read VData from the installed game and append to it."""

from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path

from tools import places

from extract_abrams_skel import DEADLOCK_CITADEL, extract_vpk_entry, read_vpk_index

PROJECT_ROOT = places.HOME
CSDK_GAME_CITADEL = Path("no CSDK yet/game/citadel")
RESOURCEINFO = Path("no CSDK yet/game/bin/win64/resourceinfo.exe")

KV3_HEADER = '<!-- kv3 encoding:text:version{e21c7f3c-8a33-41c5-9977-a76d3a32aa0d} format:generic:version{7412167c-06e9-4698-aff2-e63eb59037e7} -->\n'

_LIVE_PAK01_CACHE: tuple[int, dict[str, tuple[int, int, int, bytes]]] | None = None


def _get_live_pak01_index() -> tuple[int, dict[str, tuple[int, int, int, bytes]]]:
    global _LIVE_PAK01_CACHE
    if _LIVE_PAK01_CACHE is None:
        _LIVE_PAK01_CACHE = read_vpk_index(DEADLOCK_CITADEL / "pak01_dir.vpk")
    return _LIVE_PAK01_CACHE


TAUNT_CAMERA_BLOCK = """\t\tm_cameraSequenceCreated =
\t\t{
\t\t\tm_vecDistanceOperations =
\t\t\t[
\t\t\t\t{
\t\t\t\t\tm_eCameraOperation = "k_ECameraOp_Spring"
\t\t\t\t\tm_bValuesAreRelative = true
\t\t\t\t\tm_bSpringToDefault = false
\t\t\t\t\tm_flSpringTarget = 75.0
\t\t\t\t\tm_flSpringStrength = 6.0
\t\t\t\t},
\t\t\t\t{
\t\t\t\t\tm_eCameraOperation = "k_ECameraOp_Maintain"
\t\t\t\t\tm_flMaintainDuration = -1.0
\t\t\t\t},
\t\t\t]
\t\t\tm_vecHorizOffsetOperations =
\t\t\t[
\t\t\t\t{
\t\t\t\t\tm_eCameraOperation = "k_ECameraOp_Spring"
\t\t\t\t\tm_flSpringStrength = 6.0
\t\t\t\t\tm_bSpringToDefault = false
\t\t\t\t\tm_flSpringTarget = 20.0
\t\t\t\t},
\t\t\t\t{
\t\t\t\t\tm_eCameraOperation = "k_ECameraOp_Maintain"
\t\t\t\t\tm_flMaintainDuration = -1.0
\t\t\t\t},
\t\t\t]
\t\t}"""


def dump_data_block(rel_compiled: str, raw_bytes: bytes | None = None) -> str:
    """`raw_bytes`: a mod's version of the file, instead of the game's."""
    vpk_key = rel_compiled.replace("\\", "/")
    if raw_bytes is None:
        data_offset, entries = _get_live_pak01_index()
        if vpk_key not in entries:
            raise FileNotFoundError(f"{vpk_key} not found in live {DEADLOCK_CITADEL / 'pak01_dir.vpk'}")
        raw_bytes = extract_vpk_entry(DEADLOCK_CITADEL, data_offset, entries[vpk_key])

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=Path(vpk_key).suffix, delete=False) as tmp:
            tmp.write(raw_bytes)
            tmp_path = Path(tmp.name)
        res = subprocess.run(
            [str(RESOURCEINFO), "-game", str(CSDK_GAME_CITADEL), "-i", tmp_path.name, "-b", "DATA", "-baremode"],
            cwd=tmp_path.parent, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)

    if not res.stdout.strip().startswith("{"):
        raise RuntimeError(f"Failed to dump DATA block from live {vpk_key}:\n{res.stdout[:400]}\n{res.stderr[:400]}")
    return res.stdout


def append_before_final_brace(kv3_body: str, addition: str) -> str:
    idx = kv3_body.rfind("}")
    if idx == -1:
        raise RuntimeError("Malformed KV3 body: missing closing brace")
    return kv3_body[:idx] + addition.rstrip() + "\n}\n"
