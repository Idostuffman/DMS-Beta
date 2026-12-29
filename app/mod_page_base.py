"""What several pages of the mod window use."""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QLineEdit


def search_box(hint: str, fn: Any) -> QLineEdit:
    """Searches shortly after the last key press."""
    box = QLineEdit(placeholderText=hint, clearButtonEnabled=True)
    t = QTimer(box, singleShot=True, interval=180)
    t.timeout.connect(fn)
    box.textChanged.connect(lambda _t: t.start())
    return box


KINDS = {"tf2_mdl": "Team Fortress 2", "studio_3d": "Animation Editor", "import_file": "imported file", "pose_creator": "preset"}
MINE, GAME = "mine", "game"


def embed_glb(src: Path, dst: Path) -> None:
    """Copy a GLB and put its loose texture files inside, so it opens anywhere."""
    raw = src.read_bytes()
    n = struct.unpack_from("<I", raw, 12)[0]
    g = json.loads(raw[20:20 + n])
    data = bytearray(raw[28 + n:28 + n + struct.unpack_from("<I", raw, 20 + n)[0]]) if len(raw) > 28 + n else bytearray()
    for im in g.get("images", []):
        f = src.parent / im.get("uri", "")
        if "uri" in im and not im["uri"].startswith("data:") and f.is_file():
            data += b"\0" * (-len(data) % 4)
            blob = f.read_bytes()
            g.setdefault("bufferViews", []).append({"buffer": 0, "byteOffset": len(data), "byteLength": len(blob)})
            data += blob
            del im["uri"]
            im.update(bufferView=len(g["bufferViews"]) - 1, mimeType="image/png")
    data += b"\0" * (-len(data) % 4)
    g["buffers"][0] = {"byteLength": len(data)}
    js = json.dumps(g, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    dst.write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(js) + len(data)) + struct.pack("<I4s", len(js), b"JSON") + js
                    + struct.pack("<I4s", len(data), b"BIN\0") + data)
