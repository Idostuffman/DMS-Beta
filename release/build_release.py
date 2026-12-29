"""Makes the studio for people without Python: a folder with its own Python, a zip of it, and a setup."""

from __future__ import annotations

import argparse
import compileall
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON = "python-3.12.10-embed-amd64.zip"
CHECKED = {
    PYTHON: "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3",
    "wheels/numpy-2.5.5-cp312-cp312-win_amd64.whl": "919eb420662b0b4ba34889df503f3d5329775b0c1d5f7e5f5af4fba8315b1e30",
    "wheels/pillow-13.0.0-cp312-cp312-win_amd64.whl": "ff3fe9eb621fbb9db4c4be33ab946f6bac5f98ab50ca8d3260503653656c961b",
    "wheels/pyopengl-4.0.0-py3-none-any.whl": "0defe8fb3b230d6e29e19c0527825d2a49bef2837be0c5a0b41885e14b05624f",
    "wheels/pyside6_addons-6.12.1-cp310-abi3-win_amd64.whl": "14c5264550e47d0a0647cee989bb1568021c37c8cec976c39a492a14e9ca2bb7",
    "wheels/pyside6_essentials-6.12.1-cp310-abi3-win_amd64.whl": "b5b31abbf2d5c64e8b756d81b198744ef62b0a3c47f0e33ca87523fdd369a9ea",
    "wheels/shiboken6-6.12.1-cp310-abi3-win_amd64.whl": "2f1946526681a6b18c5cb9bc3dd40c30d1eb1e074d5ae092ab05ecdd9b50b8ff",
}
VIEWER = {
    "Source2Viewer-CLI.exe": "13ab252b5d5ffa115a79396f077abf3cbeff6cf6712e7fad8e5953e9cd442f87",
    "libSkiaSharp.dll": "1ca5ae00de5f75ea303ddca007a22823441db043e4bdf6854fab2e50f861ea3c",
    "spirv-cross.dll": "6bb6ed12a6d5f673f236a55c2071cb5f33403f8111f3cf80ebba09735e57286f",
}
QT = ("Core", "Gui", "Widgets", "OpenGL", "OpenGLWidgets", "Svg", "Multimedia", "Network")
QT_FILES = {*(f"Qt6{m}.dll" for m in QT), *(f"Qt{m}.pyd" for m in QT), "__init__.py", "_config.py", "_git_pyside_version.py", "pyside6.abi3.dll"}
QT_DLLS = re.compile(r"(msvcp|vcruntime|concrt|vccorlib|av|sw)[\w-]*\.dll")
QT_PLUGINS = ("platforms", "styles", "imageformats", "iconengines", "multimedia", "tls")
NOT_SHIPPED = {"studio_ui.html", "hud_capture", "cache", "bin", "__pycache__"}
KINDS = {".py", ".pyw", ".pyc", ".pyd", ".dll", ".exe", ".zip", "._pth", ".json", ".txt", ".md", ".png", ".jpg", ".ico", ".svg", ".cat", ".glsl", ".vert", ".frag", ".qss", ".ttf", ".otf", ".bat", ".toml", ""}


class Stop(SystemExit):
    pass


def sha(data: bytes | Path) -> str:
    return hashlib.sha256(data if isinstance(data, bytes) else data.read_bytes()).hexdigest()


def version() -> str:
    return re.search(r'^VERSION = "([\d.]+)"', (ROOT / "app/__init__.py").read_text(encoding="utf-8"), re.M)[1]  # type: ignore[index]


def wanted(name: str) -> bool:
    """Whether this file of a wheel is needed."""
    p = name.split("/")
    if name.endswith("/") or name.endswith((".pyi", ".lib", ".a", ".h", ".pyc", ".exe")) or {"tests", "include", "__pycache__"} & set(p[:-1]):
        return False
    if p[0].endswith(".dist-info"):
        return False
    if p[0] == "PySide6":
        if len(p) == 2:
            return p[1] in QT_FILES or bool(QT_DLLS.fullmatch(p[1]))
        return p[1] == "plugins" and p[2] in QT_PLUGINS and p[-1] != "qpdf.dll"
    return True


def runtime(at: Path, downloads: Path, licences: Path) -> None:
    for name, right in CHECKED.items():
        if not (downloads / name).is_file():
            raise Stop(f"{downloads / name} is missing")
        if sha(downloads / name) != right:
            raise Stop(f"{name} is not the file that was tested. Nothing was made.")
    with zipfile.ZipFile(downloads / PYTHON) as z:
        z.extractall(at)
    (at / "python312._pth").write_text("python312.zip\n.\npackages\n", encoding="utf-8")
    shutil.copyfile(at / "LICENSE.txt", licences / "Python.txt")
    for wheel in sorted((downloads / "wheels").glob("*.whl")):
        if f"wheels/{wheel.name}" not in CHECKED:
            raise Stop(f"{wheel.name} is not on the list")
        with zipfile.ZipFile(wheel) as z:
            for n in z.namelist():
                if wanted(n):
                    z.extract(n, at / "packages")
                elif ".dist-info/licenses/" in n and not n.endswith("/") and "Qt-Commercial" not in n:
                    to = licences / wheel.name.split("-")[0] / n.split("/licenses/")[1]
                    to.parent.mkdir(parents=True, exist_ok=True)
                    to.write_bytes(z.read(n))


def studio(at: Path, ci_viewer: bool = False) -> None:
    skip = lambda folder, names: [n for n in names if n == "__pycache__" or (Path(folder) == ROOT / "tools" and n in NOT_SHIPPED)]  # noqa: E731
    for d in ("app", "tools", "blender_addon", "help"):
        shutil.copytree(ROOT / d, at / d, ignore=skip)
    for name in ("DeadlockTauntStudio.pyw", "README.md", "THIRD_PARTY_CREDITS.md"):
        shutil.copyfile(ROOT / name, at / name)
    to = at / "tools/bin/Source2Viewer-CLI"
    to.mkdir(parents=True)
    for name, right in VIEWER.items():
        src = ROOT / "tools/bin/Source2Viewer-CLI" / name
        if not src.is_file() or src.stat().st_size == 0:
            raise Stop(f"{name} is missing")
        if not ci_viewer and sha(src) != right:
            raise Stop(f"{name} is not the file that was tested")
        shutil.copyfile(src, to / name)
    shutil.copyfile(ROOT / "tools/bin/Source2Viewer-CLI/THIRD_PARTY_NOTICES.txt", at.parent / "licences/Source2Viewer-notices.txt")
    (at / "installed.json").write_text(json.dumps({"version": version()}), encoding="utf-8")


def check(stage: Path) -> list[str]:
    """What must not be in it."""
    bad = []
    me = {os.environ.get("USERNAME", ""), Path.home().name} - {""}
    for f in stage.rglob("*"):
        if not f.is_file():
            continue
        rel = f.relative_to(stage).as_posix()
        kind = f.suffix.lower() if f.name != "python312._pth" else "._pth"
        if kind not in KINDS and not rel.startswith(("licences/", "runtime/packages/")):
            bad.append(f"{rel}: this kind of file is not expected")
        if not rel.startswith("runtime/") or f.suffix == ".pyc":
            data = f.read_bytes().lower()
            bad += [f"{rel}: has the name of this PC's user in it" for n in me if any(w.lower() in data for w in (f"\\{n}\\".encode(), f"/{n}/".encode(), f"\\\\{n}\\\\".encode(), n.encode() if len(n) > 4 else b"\0\0never"))]
    return bad


def newest_iscc() -> Path | None:
    for base in (Path(os.environ.get("LOCALAPPDATA", "")) / "Programs", Path(r"C:\Program Files"), Path(r"C:\Program Files (x86)")):
        for hit in sorted(base.glob("Inno Setup *"), reverse=True):
            if (hit / "ISCC.exe").is_file():
                return hit / "ISCC.exe"
    return None


def main() -> int:
    a = argparse.ArgumentParser()
    a.add_argument("--downloads", type=Path, default=ROOT / "release/downloads")
    a.add_argument("--out", type=Path, default=ROOT / "release/out")
    a.add_argument("--no-setup", action="store_true")
    a.add_argument("--ci-viewer", action="store_true")
    o = a.parse_args()
    if sys.version_info[:3] != (3, 12, 10):
        raise Stop("Run this with Python 3.12.10, the one that is shipped: the compiled files must fit.")
    stage = o.out.resolve() / "stage"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    shutil.copytree(ROOT / "release/licences", stage / "licences")
    runtime(stage / "runtime", o.downloads.resolve(), stage / "licences")
    studio(stage / "studio", ci_viewer=o.ci_viewer)

    if not compileall.compile_dir(stage, quiet=1, stripdir=str(stage), invalidation_mode=__import__("py_compile").PycInvalidationMode.UNCHECKED_HASH, workers=1):
        raise Stop("A file could not be compiled")
    (stage / "Start Deadlock Modding Studio.bat").write_bytes(b'@start "" "%~dp0runtime\\pythonw.exe" "%~dp0studio\\DeadlockTauntStudio.pyw"\r\n')
    if bad := check(stage):
        raise Stop("Not made:\n" + "\n".join(bad[:30]))
    for need in ("README.txt", "Python.txt", "LGPL-3.0.txt", "GPL-3.0.txt", "LGPL-2.1.txt", "ValveResourceFormat-MIT.txt", "Icons-Lucide-ISC-Tabler-MIT.txt", "Source2Viewer-notices.txt", "numpy", "pillow", "pyopengl"):
        if not (stage / "licences" / need).exists():
            raise Stop(f"The licence {need} is missing")
    files = [f for f in stage.rglob("*") if f.is_file()]
    print(f"{len(files)} files, {sum(f.stat().st_size for f in files) / 1e6:.0f} MB in {stage}")
    v = version()
    made = [o.out / f"Deadlock Modding Studio {v}.zip"]
    setup = None
    if not o.no_setup:
        iscc = newest_iscc()
        if not iscc:
            raise Stop("Inno Setup is not installed. With --no-setup only the zip is made.")
        setup = subprocess.Popen([str(iscc), "/Qp", f"/DVersion={v}", f"/DStage={stage}", f"/O{o.out.resolve()}", str(ROOT / "release/studio.iss")])
    with zipfile.ZipFile(made[0], "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f, f"Deadlock Modding Studio/{f.relative_to(stage).as_posix()}")
    if setup:
        if setup.wait():
            raise Stop("Inno Setup could not make the setup. Its lines above say why.")
        made.append(o.out / f"Deadlock Modding Studio Setup {v}.exe")
    (o.out / "checksums.txt").write_text("".join(f"{sha(p)}  {p.name}\n" for p in made), encoding="utf-8")
    for p in made:
        print(f"{p.name}: {p.stat().st_size / 1e6:.0f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
