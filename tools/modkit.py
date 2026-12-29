"""The mod engine: reads Deadlock's own files, applies a project's edits, and packs one installable VPK."""

from __future__ import annotations

import sys

if __name__ == "tools.modkit":
    import modkit
    sys.modules[__name__] = modkit
else:
    import facade
    import kit_base, kit_vpk, kit_projects, kit_game, kit_pictures, kit_materials, kit_compile, kit_sounds, kit_anims, kit_build, kit_install

    _PARTS = (kit_base, kit_vpk, kit_projects, kit_game, kit_pictures, kit_materials, kit_compile, kit_sounds, kit_anims, kit_build, kit_install)
    facade.join(__name__, _PARTS)
