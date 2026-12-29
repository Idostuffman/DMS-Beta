"""Effects are unpacked completely, also when a single one is missing, and nothing with holes in it is kept."""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tests")]
import effects
import modkit
from where import S

n = bad = 0


def check(what, ok):
    global n, bad
    n, bad = n + 1, bad + (not ok)
    print("ok  " if ok else "FAIL", what)


g = modkit.Game()
own = Path(S) / "effects_cache"
shutil.rmtree(own, ignore_errors=True)
own.mkdir(parents=True)
effects._cache = lambda _g: own
all_ = sorted(f[:-2] for f in g.files if "/abilities/fencer/" in f and f.endswith(".vpcf_c"))[:6]
check("one alone comes", set(effects.texts(g, all_[:1])) == set(all_[:1]))
check("the others come after it", set(effects.texts(g, all_)) == set(all_))
check("no working folder is left", not list(own.glob("new*")))
(own / "src" / all_[2]).unlink()
real, calls = g._cli, []
g._cli = lambda *a: calls.append(a) or ""
try:
    effects.texts(g, all_)
    check("a failure is told", False)
except modkit.ModError as exc:
    check("a failure is told", all_[2].rsplit("/", 1)[1] in str(exc))
check("after a second try", len(calls) == 2)
g._cli = lambda *a: calls.append(a) or (real(*a) if len(calls) == 4 else "")
check("the second try is used", set(effects.texts(g, all_)) == set(all_))
print(f"{n - bad} passed, {bad} failed")
sys.exit(bool(bad))
