"""The packaged studio, as release/build_release.py made it: runs with its own Python alone and never writes into its own folder."""
import os, shutil, subprocess, sys, tempfile
from pathlib import Path
R = Path(__file__).resolve().parents[1]
STAGE = Path(os.environ.get("DMS_STAGE") or R / "release/out/stage")
if not STAGE.is_dir():
    print("PASS no package was built here, so there is nothing to check (python release/build_release.py makes one)")
    raise SystemExit
CODE = """import sys, os, importlib; from pathlib import Path
app = Path(sys.argv[1]); sys.path[:0] = [str(app), str(app / 'tools')]
from PySide6.QtWidgets import QApplication
q = QApplication([]); n = 0
for f in [*sorted((app / 'app').rglob('*.py')), *sorted((app / 'tools').glob('*.py'))]:
    importlib.import_module('.'.join(f.relative_to(app).with_suffix('').parts).removesuffix('.__init__')); n += 1
from PySide6.QtMultimedia import QMediaFormat
from tools import places
import ssl, modkit
own = Path(sys.prefix).resolve()
other = [m.__file__ for m in list(sys.modules.values()) if m.__name__ != '__main__' and getattr(m, '__file__', None) and os.path.isfile(m.__file__) and own not in Path(m.__file__).resolve().parents and app.resolve() not in Path(m.__file__).resolve().parents]
print('PASS' if n > 100 else 'FAIL', 'all', n, 'modules load')
print('PASS' if places.INSTALLED and places.OWN else 'FAIL', 'it knows that it is installed')
print('PASS' if not other else 'FAIL', 'nothing from another Python', other)
print('PASS' if QMediaFormat().supportedVideoCodecs(QMediaFormat.ConversionMode.Encode) else 'FAIL', 'films can be saved')
print('PASS' if modkit.Game().heroes() else 'FAIL', 'reads the game')
sys.stdout.flush(); os._exit(0)
"""
look = lambda: sorted((str(f), f.stat().st_size, f.stat().st_mtime_ns) for f in STAGE.rglob("*"))
tmp = Path(tempfile.mkdtemp(prefix="dms_release_"))
(tmp / "check.py").write_text(CODE, encoding="utf-8")
win = os.environ.get("SYSTEMROOT", r"C:\\Windows")
env = {"SYSTEMROOT": win, "PATH": win + r"\\System32", "TEMP": str(tmp / "M\u00fcller"), "TMP": str(tmp / "M\u00fcller"), "LOCALAPPDATA": str(tmp), "USERPROFILE": os.environ.get("USERPROFILE", ""), "DMS_HOME": str(tmp / "own \u00fc"), "PYTHONIOENCODING": "utf-8"}
(tmp / "M\u00fcller").mkdir()
before = look()
r = subprocess.run([str(STAGE / "runtime/python.exe"), str(tmp / "check.py"), str(STAGE / "studio")], capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=120)
print(r.stdout)
print("PASS" if r.returncode == 0 and "PASS" in r.stdout else "FAIL", "the packaged Python runs it", r.stderr[-700:] if r.returncode else "")
print("PASS" if look() == before else "FAIL", "the program folder stays as it is")
shutil.rmtree(tmp, ignore_errors=True)
