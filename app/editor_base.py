"""What the parts of the Animation Editor share."""

from __future__ import annotations

from PySide6.QtCore import QThread, Signal

from tools import asset_catalog


class _AssetExtractThread(QThread):
    ready = Signal(str, str, str, str, str, str)
    failed = Signal(str)

    def __init__(self, vpk_path: str, deadlock_dir: str, display_name: str, category: str, attach_bone: str, with_anims: bool, mode: str) -> None:
        super().__init__()
        self.vpk_path = vpk_path
        self.deadlock_dir = deadlock_dir
        self.display_name = display_name
        self.category = category
        self.attach_bone = attach_bone
        self.with_anims = with_anims
        self.mode = mode

    def run(self) -> None:
        try:
            glb = asset_catalog.extract_asset_glb(
                self.vpk_path,
                deadlock_dir=self.deadlock_dir or None,
                with_anims=self.with_anims,
            )
            self.ready.emit(self.vpk_path, str(glb), self.display_name, self.category, self.attach_bone, self.mode)
        except Exception as exc:
            self.failed.emit(str(exc))


ABRAMS_VPK = "models/heroes_wip/abrams/abrams.vmdl_c"
START_HINT = "Click a joint to pose it. W moves hands, feet and pelvis; E rotates."
OBJ_CHANNELS = ["obj_pos", "obj_rot", "obj_scale"]
ONLY_HERO = "Only the hero's moves and the sound go into the game. Props, lights and cameras stay in the editor."
