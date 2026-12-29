"""Master build script: stages, compiles all mod assets via CSDK 13, and packs dist/pak50_dir.vpk (VPK v2)."""

from __future__ import annotations

import hashlib
import shutil
import struct
import zlib
from pathlib import Path

from tools import places

import extract_abrams_skel

PROJECT_ROOT = places.HOME
CONTENT_DIR = PROJECT_ROOT / "content"
DIST_DIR = PROJECT_ROOT / "dist"

CSDK_ROOT = Path("no CSDK yet")
CSDK_GAME_CITADEL = CSDK_ROOT / "game" / "citadel"
CSDK_ADDON_CONTENT = CSDK_ROOT / "content" / "citadel_addons" / "deadlock_taunt_mod"
CSDK_ADDON_GAME = CSDK_ROOT / "game" / "citadel_addons" / "deadlock_taunt_mod"
RESOURCECOMPILER = CSDK_ROOT / "game" / "bin" / "win64" / "resourcecompiler.exe"
RESOURCEINFO = CSDK_ROOT / "game" / "bin" / "win64" / "resourceinfo.exe"

def stage_content_to_csdk() -> None:
    if CSDK_ADDON_CONTENT.exists():
        shutil.rmtree(CSDK_ADDON_CONTENT)
    shutil.copytree(CONTENT_DIR, CSDK_ADDON_CONTENT)
    print(f"Staged content/ -> {CSDK_ADDON_CONTENT}")


def build_vpk_v2(files_map: dict[str, bytes], out_vpk: Path) -> None:
    """Write a valid Source 2 VPK v2 archive with all file data embedded inline (archive_index=0x7FFF)."""

    tree: dict[str, dict[str, list[tuple[str, bytes]]]] = {}
    for rel, data in sorted(files_map.items()):
        p = Path(rel)
        ext = p.suffix.lstrip(".") or " "
        stem = p.stem
        parent = p.parent.as_posix()
        if parent == ".":
            parent = " "
        tree.setdefault(ext, {}).setdefault(parent, []).append((stem, data))


    tree_buf = bytearray()
    patch_positions: list[tuple[int, int, int, int]] = []
    data_blob = bytearray()

    for ext in sorted(tree):
        tree_buf.extend(ext.encode("utf-8") + b"\x00")
        for parent in sorted(tree[ext]):
            tree_buf.extend(parent.encode("utf-8") + b"\x00")
            for stem, data in sorted(tree[ext][parent]):
                tree_buf.extend(stem.encode("utf-8") + b"\x00")
                crc = zlib.crc32(data) & 0xFFFFFFFF
                d_off = len(data_blob)
                d_len = len(data)
                data_blob.extend(data)
                entry_pos = len(tree_buf)
                tree_buf.extend(struct.pack("<IHHIIH", crc, 0, 0x7FFF, d_off, d_len, 0xFFFF))
                patch_positions.append((entry_pos, crc, d_off, d_len))
            tree_buf.extend(b"\x00")
        tree_buf.extend(b"\x00")
    tree_buf.extend(b"\x00")

    tree_size = len(tree_buf)
    header_v2 = struct.pack(
        "<IIIIIII",
        0x55AA1234,
        2,
        tree_size,
        len(data_blob),
        0,
        48,
        0,
    )

    tree_md5 = hashlib.md5(tree_buf).digest()
    archive_md5_section_md5 = hashlib.md5(b"").digest()
    whole = hashlib.md5(header_v2)
    for part in (tree_buf, data_blob, tree_md5, archive_md5_section_md5):
        whole.update(part)

    out_vpk.parent.mkdir(parents=True, exist_ok=True)
    with out_vpk.open("wb") as f:
        for part in (header_v2, tree_buf, data_blob, tree_md5, archive_md5_section_md5, whole.digest()):
            f.write(part)
    print(f"Packed {len(files_map)} files into {out_vpk} ({out_vpk.stat().st_size:,} bytes)")


def verify_vpk(vpk_path: Path, expected_rels: list[str]) -> None:
    data_offset, entries = extract_abrams_skel.read_vpk_index(vpk_path)
    missing = [r for r in expected_rels if r not in entries]
    if missing:
        raise RuntimeError(f"VPK verification failed! Missing: {missing}")
    print(f"VPK verification passed: all {len(expected_rels)} entries present.")


def main() -> None:
    import taunt_studio_pipeline

    taunt_studio_pipeline.build_mod_from_manifest()


if __name__ == "__main__":
    main()
