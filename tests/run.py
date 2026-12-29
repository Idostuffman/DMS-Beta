"""Runs the studio's tests: `python tests/run.py`, or only some: `python tests/run.py sounds parts`.

They read your installed Deadlock and compile with the CSDK, but write only to tools/cache/tests and to add-on folders of their own, and never
install anything or start the game. A few need other mods or Blender and say SKIP without them. Each test is its own process. --sweeps adds the long runs over every hero and object, --list only names
them, -j N sets how many run at once (3), --keep leaves the files they made.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "tools" / "cache" / "tests"
LIMIT = 300
LONGER = {"test_map_scene hideout": 900, "test_map_scene sandbox": 600, "test_map_parts sandbox": 600, "test_map_parts match": 900}  # they make a whole map
SIGN = os.environ.get("DMS_TEST_SIGN") or "dms_test"  # another copy of the studio that tests at the same time needs another one
PARTS = {  # tests that are split, so that no single one takes long
    "test_stories": ["engine", "window"], "test_story_projects": ["engine", "window"], "test_story_review": ["engine", "versions", "mods", "model"], "test_story_anims": ["engine", "bodies", "page", "editor", "guns"],
    "test_window": ["skins", "models", "anims", "sounds pics taunts", "files project errors", "build"],
    "test_sounds_build": list("abcdef"), "test_objects_build": list("abc"), "test_editor_feet": ["a", "b"], "test_clips_engine": ["", "build"],
    "test_sounds_page": ["", "big"], "test_text_fits": ["1100 640 pages", "1100 640 sounds", "1100 640 heroes", "1024 540 pages", "1024 540 sounds", "1024 540 heroes", "1024 540 windows", "1920 1080 pages", "1100 640 windows"],
    "test_taunt_heroes": ["model", "graph", "clips Abrams Haze Billy", "clips Vyper Viscous Dynamo", "clips Ivy Mina Mirage", "clips Lady_Geist Sinclair Rem", "data"], "test_taunt_mod": ["mixed", "old", "two"],
    "test_setup": ["find", "window"], "test_blender_addon": ["panel", "checks", "hero Haze", "hero Abrams", "part Haze", "install"], "test_blender_box": ["engine", "window"], "test_stage": ["read", "back", "light"], "test_map_scene": ["", "sandbox", "hideout"], "test_cast": ["scene", "moves"], "test_stage_panel": ["panel", "back", "way"], "test_map_panel": ["panel", "things", "way"], "test_map_parts": ["", "sandbox", "match"], "test_games": ["engine", "question", "window", "moves"], "test_sfm": ["folder", "theirs", "still Haze", "model Haze", "model Abrams", "model Billy", "colors Lady Geist", "colors Vyper", "colors Mirage", "back Haze", "back Abrams", "window"], "test_part_blender": ["engine Abrams", "engine Haze", "engine Billy", "colors Lady Geist", "colors Vyper", "colors Pocket", "window"], "test_formats": ["out Haze", "out Abrams", "back", "model Haze", "model Abrams", "colors Lady Geist", "colors Vyper", "colors McGinnis", "window out", "window back"], "test_blender": ["bones Haze", "bones Abrams", "shape new", "shape look", "window", "many"], "test_story_models": ["page", "body", "build", "hero", "moves", "drag"], "test_story_pictures": ["engine", "window", "sounds"], "test_template_engine": list("abcd"), "test_hud": ["window", "build"], "test_world": ["window", "build"], "test_map_light": ["blocks", "game"], "test_care": ["engine", "window"], "test_forms": ["looks", "changes"], "test_photos": ["photos", "films"], "test_points": ["read", "thin", "light", "picked", "build", "window", "versions", "big", "parts"], "test_forms_clips": [f"{k} 4" for k in range(4)], "test_text_fits_parts": ["1100 650 Billy"],
    "test_swing_page": ["Paige", "Haze"], "test_model_check": ["words", "heroes 1", "heroes 2", "real"], "test_hero_swap": ["words", "Haze", "Abrams", "Warden", "Paige"], "test_story_gaps": ["write", "words", "pics", "blend", "dmx", "window"],
    "sweep_clips": [f"{k} 4" for k in range(4)], "sweep_effects": [f"{k} 12" for k in range(12)], "sweep_objects": [f"{k} 4" for k in range(4)],
}
ALONE = ("test_launcher_twice", "test_safety_window")  # they need the keyboard focus, or the studio's own lock


def jobs(words: list[str], sweeps: bool) -> list[tuple[str, list[str]]]:
    names = sorted(p.stem for p in HERE.glob("test_*.py")) + (sorted(p.stem for p in HERE.glob("sweep_*.py")) if sweeps or any("sweep" in w for w in words) else [])
    return [(n, args.split()) for n in names if not words or any(w in n for w in words) for args in PARTS.get(n, [""])]


def run(job: tuple[str, list[str]]) -> tuple[str, bool, str, float]:
    name, args = job
    tag = "_".join([name, *args])
    out, t = OUT / tag, time.time()
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "DMS_TEST_OUT": str(out), "DMS_ADDON": f"{SIGN}_{tag}"[:60], "PYTHONIOENCODING": "utf-8"}
    with (out / "log.txt").open("w", encoding="utf-8") as log:
        try:
            code: int | str = subprocess.run([sys.executable, str(HERE / f"{name}.py"), *args], stdout=log, stderr=subprocess.STDOUT, env=env, cwd=HERE, timeout=LONGER.get(" ".join(job[:1] + tuple(args)), LIMIT)).returncode
        except subprocess.TimeoutExpired:
            code = "took too long"
    text = (out / "log.txt").read_text(encoding="utf-8", errors="replace")
    good = len(re.findall(r"^(?:PASS|ok)\b", text, re.M))
    bad = re.findall(r"^(?:FAIL|CUT)\b.*", text, re.M)
    if code != 0 and not bad:
        bad.append(f"ended with {code}: {text.strip().splitlines()[-1][:200] if text.strip() else ''}")
    skipped = re.search(r"^SKIP\b.*", text, re.M)
    if not good and not bad and not skipped and "0 failed" not in text:
        bad.append("nothing was checked")
    note = f"{good} passed" + (f", {skipped[0]}" if skipped else "") + (", stopped early to save time" if re.search(r"^TIME\b", text, re.M) else "") + "".join(f"\n      {b[:240]}" for b in bad)
    return " ".join([name, *args]), not bad and (code == 0), note, time.time() - t


def clean(todo: list[tuple[str, list[str]]], keep: bool) -> None:
    """Only what this run made; another one may be going on."""
    tags = ["_".join([n, *x]) for n, x in todo]
    sys.path.insert(0, str(ROOT / "tools"))
    import taunt_studio_pipeline as pipe
    csdk = Path(pipe.load_manifest()["paths"]["csdk_root_dir"])
    for side in ("content", "game"):
        for t in tags:
            shutil.rmtree(csdk / side / "citadel_addons" / f"{SIGN}_{t}"[:60], ignore_errors=True)
    if not keep:
        for t in tags:
            shutil.rmtree(OUT / t, ignore_errors=True)


def main() -> int:
    sys.dont_write_bytecode = True
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("words", nargs="*", help="only tests with one of these words in their name")
    ap.add_argument("-j", type=int, default=3)
    ap.add_argument("--sweeps", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    todo = jobs(a.words, a.sweeps)
    if a.list or not todo:
        print("\n".join(" ".join([n, *x]) for n, x in todo) or "No test has that name. Use --list to see them all.")
        return not todo
    sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
    from app.recovery import Lock
    lock = Lock(OUT / "run.lock")
    if not lock.take():
        print("The tests are running already.")
        return 1
    t, failed = time.time(), []

    def show(r: tuple[str, bool, str, float]) -> None:
        print(f"{'ok  ' if r[1] else 'FAIL'} {r[0]:<42} {r[3]:5.0f} s  {r[2]}", flush=True)
        if not r[1]:
            failed.append(r[0])
        elif not a.keep:
            shutil.rmtree(OUT / r[0].replace(" ", "_"), ignore_errors=True)  # at once: all of them together need some gigabytes

    try:
        with ThreadPoolExecutor(max(1, a.j)) as pool:
            for r in pool.map(run, [j for j in todo if j[0] not in ALONE]):
                show(r)
        for j in todo:
            if j[0] in ALONE:
                show(run(j))
    finally:
        clean([j for j in todo if " ".join([j[0], *j[1]]) not in failed], a.keep)
        clean([j for j in todo if " ".join([j[0], *j[1]]) in failed], True)
        lock.release()
    print(f"\n{len(todo) - len(failed)} of {len(todo)} went well in {time.time() - t:.0f} s." + (f" See log.txt in {OUT}." if failed else ""))
    return bool(failed)


if __name__ == "__main__":
    sys.exit(main())
