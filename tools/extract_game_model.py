"""Download Source2Viewer-CLI (ValveResourceFormat) and extract genuine Deadlock 3D models (.glb)."""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import struct
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from tools import places, steam
from typing import Callable

PROJECT_ROOT = places.HOME
BIN_DIR = places.PROGRAM / "tools" / "bin" / "Source2Viewer-CLI"
FETCHED = places.HOME / "bin" / "Source2Viewer-CLI" if places.OWN else BIN_DIR
CACHE_DIR = places.CACHE
ABRAMS_GLB = CACHE_DIR / "abrams_real.glb"

VRF_URL = "https://github.com/ValveResourceFormat/ValveResourceFormat/releases/download/21.2/cli-windows-x64.zip"
VRF_SHA256 = "13ab252b5d5ffa115a79396f077abf3cbeff6cf6712e7fad8e5953e9cd442f87"


def ensure_vrf_cli(log_cb: Callable[[str], None] = print) -> Path:
    for at in (BIN_DIR, FETCHED):
        exe = next(at.rglob("Source2Viewer-CLI.exe"), None) if at.exists() else None
        if exe is not None and exe.exists():
            return exe

    FETCHED.mkdir(parents=True, exist_ok=True)
    log_cb(f"Downloading Source2Viewer-CLI from {VRF_URL}...")
    req = urllib.request.Request(VRF_URL, headers={"User-Agent": "DeadlockTauntStudio"})
    data = urllib.request.urlopen(req, timeout=120).read()
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        name = next((n for n in zf.namelist() if n.endswith("Source2Viewer-CLI.exe")), "")
        if not name or hashlib.sha256(zf.read(name)).hexdigest() != VRF_SHA256:
            raise RuntimeError("The download of Source2Viewer is not the expected file. Check your internet connection and try again.")
        zf.extractall(FETCHED)
    exe = FETCHED / name
    log_cb(f"Extracted Source2Viewer-CLI to {exe}")
    return exe


def _find_deadlock_dir() -> Path:
    manifest_path = PROJECT_ROOT / "taunts_manifest.json"
    if manifest_path.exists():
        try:
            m = json.loads(manifest_path.read_text(encoding="utf-8"))
            p = Path(m.get("paths", {}).get("deadlock_citadel_dir", ""))
            if (p / "pak01_dir.vpk").exists():
                return p
        except Exception:
            pass
    for cand in (lib / "steamapps/common/Deadlock/game/citadel" for lib in steam.libraries()):
        if (cand / "pak01_dir.vpk").exists():
            return cand
    raise FileNotFoundError("Deadlock game\\citadel\\pak01_dir.vpk not found. Check Settings.")


def extract_abrams_glb(
    deadlock_dir: str | Path | None = None,
    force: bool = False,
    log_cb: Callable[[str], None] = print,
) -> Path:
    if ABRAMS_GLB.exists() and not force:
        return ABRAMS_GLB

    dl_dir = Path(deadlock_dir) if deadlock_dir else _find_deadlock_dir()
    vpk_path = dl_dir / "pak01_dir.vpk"
    if not vpk_path.exists():
        raise FileNotFoundError(f"VPK not found: {vpk_path}")

    exe = ensure_vrf_cli(log_cb=log_cb)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="s2v_abrams_") as tmp:
        tmp_dir = Path(tmp)
        cmd = [
            str(exe),
            "-i", str(vpk_path),
            "-f", "models/heroes_wip/abrams/abrams.vmdl_c",
            "-d",
            "--gltf_export_format", "glb",
            "--gltf_export_materials",
            "--game", str(dl_dir),
            "-o", str(tmp_dir),
        ]
        log_cb("Extracting genuine Abrams 3D model + textures from Deadlock...")
        proc = subprocess.run(cmd, capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if proc.returncode != 0:
            raise RuntimeError(f"Source2Viewer-CLI failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}")

        glbs = list(tmp_dir.rglob("*.glb"))
        if not glbs:
            raise RuntimeError(f"No .glb produced by Source2Viewer-CLI.\n{proc.stdout}\n{proc.stderr}")
        glb_src = glbs[0]
        shutil.copy2(glb_src, ABRAMS_GLB)
        pngs = list(glb_src.parent.glob("*.png"))
        for png in pngs:
            shutil.copy2(png, CACHE_DIR / png.name)
        log_cb(f"Saved genuine Abrams model: {ABRAMS_GLB} ({ABRAMS_GLB.stat().st_size:,} bytes, {len(pngs)} textures)")
    return ABRAMS_GLB


def inspect_glb_summary(glb_path: Path) -> dict:
    raw = glb_path.read_bytes()
    magic, ver, length = struct.unpack_from("<III", raw, 0)
    assert magic == 0x46546C67 and ver == 2, "Not a valid GLB v2"
    pos = 12
    gltf = {}
    while pos < length:
        clen, ctype = struct.unpack_from("<II", raw, pos)
        cdata = raw[pos + 8:pos + 8 + clen]
        if ctype == 0x4E4F534A:
            gltf = json.loads(cdata.decode("utf-8"))
        pos += 8 + clen
    return {
        "extensionsUsed": gltf.get("extensionsUsed", []),
        "meshes": len(gltf.get("meshes", [])),
        "skins": len(gltf.get("skins", [])),
        "materials": len(gltf.get("materials", [])),
        "images": len(gltf.get("images", [])),
        "nodes": len(gltf.get("nodes", [])),
    }


if __name__ == "__main__":
    out = extract_abrams_glb(force="--force" in __import__("sys").argv)
    print("GLB summary:", inspect_glb_summary(out))
