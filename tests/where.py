"""Where the tests find the studio, and the one folder they write to. Imported first by every test."""
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
R = Path(__file__).resolve().parents[1]
S = Path(os.environ.get("DMS_TEST_OUT") or R / "tools" / "cache" / "tests" / Path(sys.argv[0]).stem)
S.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("DMS_ADDON", f"dms_test_{Path(sys.argv[0]).stem[:40]}_{os.getpid()}")  # its own folder in the CSDK
for p in (str(R / "tests"), str(R / "tools"), str(R)):
    if p not in sys.path:
        sys.path.insert(0, p)
os.chdir(R)

import hat  # noqa: E402


def _uncaught(kind, exc, trace):
    """An error inside a button or a timer would only be printed, and the test would go on as if nothing had happened."""
    print("FAIL uncaught", kind.__name__, exc, flush=True)
    sys.__excepthook__(kind, exc, trace)


sys.excepthook = _uncaught


def need(what: str, there: object) -> None:
    """Ends a test that needs something which is not on this computer."""
    if not there:
        print("SKIP needs", what, flush=True)
        os._exit(0)


def need_mods(count: int = 1) -> None:
    """Some tests look at animations changed by other mods, and need such mods in Deadlock's addons folder."""
    import modkit
    mods = [m for m in modkit.mod_animations(modkit.Game()) if any("melee_hit" in c for c in m["clips"])]
    need(f"{count} installed mod(s) that change Yamato's melee_hit animation", len(mods) == count if count > 1 else mods)

HAT = str(S / "hat.glb")  # a small model with colours, shine and glow
hat.hat(HAT)
