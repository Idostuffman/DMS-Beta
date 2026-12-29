"""Starts Deadlock in its Sandbox with a chosen hero."""

from __future__ import annotations

import html
import re
import secrets
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

import dmm
import modkit
from modkit import ModError
from tools import taunt_heroes

APP_ID = "1422450"
MAP = "new_player_basics"
PICK = "dms_hero"
HELPER = "panorama/layout/hud_sandbox_tutorial.vxml_c"
_JS = "(() => { let n = 0; const look = () => { $.DispatchEvent('CitadelConCommand', 'execifexists %s'); if (++n < 1800) $.Schedule(0.5, look); }; look(); })()" % PICK
UPDATED = 30.0
READY = re.compile(r"OnGameStateChanged: GameInProgress\b")


def steam_exe(game: modkit.Game) -> Path:
    found: list[Path] = []
    if sys.platform == "win32":
        import winreg
        for root, key, name in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamExe"), (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")):
            try:
                with winreg.OpenKey(root, key) as k:
                    p = Path(winreg.QueryValueEx(k, name)[0])
                found.append(p if p.suffix.lower() == ".exe" else p / "steam.exe")
            except OSError:
                pass
    found += [p / "steam.exe" for p in game.dir.parents]
    for p in found:
        if p.is_file():
            return p
    raise ModError("Steam was not found.\nIt is needed to start Deadlock. Start Deadlock yourself and open Sandbox Mode there; your mod is installed.")


def pids() -> list[int]:
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq deadlock.exe", "/NH", "/FO", "CSV"], capture_output=True, text=True, errors="replace", creationflags=modkit.NO_WINDOW)
    return [int(m[1]) for m in re.finditer(r'^"deadlock\.exe","(\d+)"', r.stdout, re.M | re.I)]


def hero_for(edits: list[dict[str, Any]], heroes: list[dict[str, Any]], shown: dict[str, Any] | None, taunts: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
    """Who to play: the hero on screen if the mod changes them, else the one changed last, else one who has a taunt, else whoever is on screen."""
    by_id = {h["id"]: h for h in heroes}
    by_id.update({h["id"]: by_id[h["of"]] for h in heroes if h.get("of") in by_id})
    changed = [by_id[e["hero"]]["id"] for e in edits if e.get("on", True) and e.get("hero") in by_id]
    shown = by_id.get((shown or {}).get("id"))
    if shown and shown["id"] in changed:
        return shown
    if changed:
        return by_id[changed[-1]]
    can = [h["id"] for t in taunts or [] for h in taunt_heroes.heroes_of(t, heroes)]
    if can:
        return shown if shown and shown["id"] in can else by_id[can[0]]
    return shown or by_id.get("hero_atlas") or (heroes[0] if heroes else None)


def helper(game: modkit.Game, log: modkit.Log = print) -> dict[str, bytes]:
    """The game's own panel plus the helper script, made once for each version of the game."""
    kept = game.cache / "sandbox" / "helper.vxml_c"
    if kept.exists():
        return {HELPER: kept.read_bytes()}
    log("Preparing the test in the Sandbox")
    made = next(iter(game.decompile(HELPER).rglob("*xml")), None)
    text = made.read_text("utf-8", errors="replace") if made else ""
    root = re.search(r"</styles>.*?<Panel\b(?![^>]*\bonload=)", text, re.S)
    if not root:
        raise ModError("Deadlock changed its Sandbox screen, so a test can't be started from here.\nPress \"" + dmm.button() + f"\"{f', add the mod in {dmm.NAME}' if dmm.installed() else ''}, start Deadlock and open Sandbox Mode there.")
    text = text[:root.end()] + f' onload="{html.escape(_JS, quote=True).replace("&#x27;", "&apos;")}"' + text[root.end():]
    cc = modkit.Compiler(game, log)
    try:
        cc.reset()
        rel = HELPER.replace(".vxml_c", ".xml")
        (cc.content / rel).parent.mkdir(parents=True, exist_ok=True)
        (cc.content / rel).write_text(text, encoding="utf-8")
        cc.run([rel])
        data = (cc.out / HELPER).read_bytes()
    finally:
        cc.clear()
    modkit.save_bytes(kept, data)
    return {HELPER: data}


LONE = modkit.TRIAL


def lone_out(game: modkit.Game, age: float = 0) -> None:
    """Takes out what `lone_in` or `trial_in` left, if it is at least `age` seconds old. Never while Deadlock runs: Windows would let the file go, and"""
    from tools import extract_abrams_skel
    import hud
    if pids():
        return
    left = False
    for f in (game.dir / "addons").glob("pak??_dir.vpk"):
        try:
            if LONE in extract_abrams_skel.read_vpk_index(f)[1]:
                if time.time() - f.stat().st_mtime >= age:
                    f.unlink()
                else:
                    left = True
        except (OSError, ValueError, struct.error, IndexError, SystemExit, ModError):
            pass
    if not left:
        hud.remove_fonts(game, trial_only=True)


def lone_in(game: modkit.Game, log: modkit.Log = print) -> None:
    """The helper without a mod, for a test when there is no mod to try. It has no note of the studio, so it doesn't count as one of the user's mods."""
    if pids():
        raise ModError("Deadlock is still running. Close it first.")
    lone_out(game)
    files = {**helper(game, log), LONE: b"Only for a test from Deadlock Modding Studio. It can be deleted."}
    addons = game.dir / "addons"
    free = next((f for n in range(99, 0, -1) if not (f := addons / f"pak{n:02d}_dir.vpk").exists()), None)
    if not free:
        raise ModError("All 99 places for mods are taken. Turn one off in the Mod Library first.")
    tmp = free.with_suffix(".tmp")
    try:
        addons.mkdir(exist_ok=True)
        modkit.build_mod.build_vpk_v2(files, tmp)
        tmp.replace(free)
    except OSError as exc:
        raise ModError(f"The test could not be prepared in the game's folder. Is the disk full?\n({exc})") from None
    finally:
        tmp.unlink(missing_ok=True)


def trial_files(game: modkit.Game, log: modkit.Log = print) -> dict[str, bytes]:
    """What a mod gets that is only put into the game for one test."""
    return {**helper(game, log), LONE: b"Only for a test from Deadlock Modding Studio. It can be deleted."}


def trial_slot(game: modkit.Game) -> Path:
    """The first free place: the game takes the mod with the lowest number."""
    addons = game.dir / "addons"
    free = next((f for n in range(1, 100) if not (f := addons / f"pak{n:02d}_dir.vpk").exists()), None)
    if not free:
        raise ModError("All 99 places for mods are taken. Turn one off first.")
    return free


def rivals(game: modkit.Game, files: set[str]) -> dict[str, list[str]]:
    """Mods that the game would read before the copy for a test, and what they change of the same."""
    out, slot = {}, trial_slot(game).name
    for p in sorted((game.dir / "addons").glob("pak??_dir.vpk")):
        try:
            got = modkit.vpk_files(p)
        except ModError:
            continue
        if p.name < slot and LONE not in got and (both := sorted((files - {modkit.MARKER}) & got)):
            out[p.name] = both
    return out


def trial_in(game: modkit.Game, vpk: Path, log: modkit.Log = print, project: dict[str, Any] | None = None) -> Path:
    """A mod built with `trial_files`, only until the game is closed (`lone_out`). The one mod that goes into the addons folder where a mod manager looks after it."""
    import hud
    if pids():
        raise ModError("Deadlock is still running. Close it first.")
    lone_out(game)
    if LONE not in modkit.vpk_files(vpk):
        raise ModError("This mod file was not built for a test, so it was not put into Deadlock.")
    to = trial_slot(game)
    tmp = to.with_suffix(".tmp")
    try:
        to.parent.mkdir(exist_ok=True)
        modkit.shutil.copyfile(vpk, tmp)
        tmp.replace(to)
    except OSError as exc:
        raise ModError(f"The test could not be prepared in the game's folder. Is the disk full?\n({exc})") from None
    finally:
        tmp.unlink(missing_ok=True)
    if project:
        hud.install_fonts(game, project, trial=True, log=log)
    log(f"Put into Deadlock for this test as {to.name}. It is taken out again when you close the game.")
    return to


def _tidy(game: modkit.Game) -> None:
    try:
        (game.dir / "cfg" / f"{PICK}.cfg").unlink(missing_ok=True)
    except OSError:
        pass


class Run:
    """One start of the game. `wait` blocks until the hero is there; `stop` ends the waiting, not the game. Hero "": until the Sandbox is there,"""

    def __init__(self, game: modkit.Game, hero: str) -> None:
        if hero and not re.fullmatch(r"hero_\w+", hero):
            raise ModError("This hero can't be played in the Sandbox.")
        self.game, self.hero, self.pid = game, hero, 0
        self.mark = secrets.token_hex(4)
        self.log = game.dir / "console.log"
        self.stopped = threading.Event()
        self.files = self._files()

    def command(self) -> list[str]:
        return [str(steam_exe(self.game)), "-applaunch", APP_ID, "-condebug", "-dmstest", self.mark, "+map", MAP]

    def start(self) -> None:
        cmd = self.command()
        if pids():
            raise ModError("Deadlock is still running. Close it first.")
        cfg = self.game.dir / "cfg"
        try:
            cfg.mkdir(exist_ok=True)
            (cfg / f"{PICK}.cfg").unlink(missing_ok=True)
            subprocess.Popen(cmd, creationflags=modkit.NO_WINDOW, close_fds=True)
        except OSError as exc:
            _tidy(self.game)
            raise ModError(f"Deadlock could not be started.\n({exc})") from None

    def stop(self) -> None:
        self.stopped.set()

    def _files(self) -> list[tuple[int, int]]:
        """Changes when Steam updates the game."""
        out = []
        for f in (self.game.pak, self.game.dir / "steam.inf"):
            try:
                out.append(((st := f.stat()).st_mtime_ns, st.st_size))
            except OSError:
                out.append((0, 0))
        return out

    def wait(self, say: Callable[[str], None] = lambda _t: None, start_limit: float = 420, load_limit: float = 420) -> bool:
        """True when the hero is in the Sandbox, False when stopped. Raises ModError when it doesn't work out."""
        try:
            return self._wait(say, start_limit, load_limit)
        finally:
            _tidy(self.game)

    def _read(self, at: int) -> tuple[str, int]:
        """The log's new whole lines."""
        try:
            with self.log.open("rb") as f:
                f.seek(at)
                data = f.read()
        except OSError:
            return "", at
        data = data[:data.rfind(b"\n") + 1]
        return data.decode("utf-8", "replace"), at + len(data)

    def _wait(self, say: Callable[[str], None], start_limit: float, load_limit: float) -> bool:
        say("Deadlock is starting")
        limit, at, seen, asked, looked, updated = time.monotonic() + start_limit, 0, False, 0.0, 0.0, 0.0
        here = re.compile(rf"Loaded hero \d+/{re.escape(self.hero)}\s*$", re.M)
        while not self.stopped.wait(0.15):
            now = time.monotonic()
            if not seen:
                text, _ = self._read(0)
                if self.mark in text:
                    seen, limit = True, now + load_limit
                    say("Deadlock is loading the Sandbox")
            if now - looked > 2:
                looked, running = now, pids()
                if running:
                    self.pid = self.pid or running[0]
                elif self.pid:
                    raise ModError("Deadlock closed before the Sandbox was ready.\nTry once more. If it keeps happening, turn your changes off one by one to find the one it doesn't like.")
                elif not updated and self._files() != self.files:
                    updated = now
                    say("Steam is updating Deadlock")
                elif updated and now - updated > UPDATED:
                    raise ModError("Steam has just updated Deadlock and did not start it.\nPress the test button again: your mod is then built for the new version.")
            if seen:
                text, at = self._read(at)
                if not asked and (m := READY.search(text)):
                    if not self.hero:
                        self.pid = self.pid or next(iter(pids()), 0)
                        return True
                    text, asked, limit = text[m.end():], now, now + 60
                    modkit.save_bytes(self.game.dir / "cfg" / f"{PICK}.cfg", f"selecthero {self.hero}\n".encode())
                if asked and here.search(text):
                    self.pid = self.pid or next(iter(pids()), 0)
                    return True
            if now > limit:
                if asked:
                    raise ModError("The Sandbox is open, but the hero could not be chosen.\nIn the game, hold Tab and press Change Hero.")
                raise ModError("Deadlock did not get to the Sandbox.\n" + ("In the game, open Sandbox Mode yourself; your mod is installed." if self.pid else "Look at Steam: it may be updating the game or asking something."))
        return False


def close(pid: int, limit: float = 20) -> bool:
    """Asks the Deadlock this studio started to close, like its window's X does. False when it doesn't."""
    if pid not in pids():
        return True
    subprocess.run(["taskkill", "/PID", str(pid)], capture_output=True, creationflags=modkit.NO_WINDOW)
    end = time.monotonic() + limit
    while time.monotonic() < end:
        if pid not in pids():
            return True
        time.sleep(0.5)
    return False
