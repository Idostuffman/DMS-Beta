"""Starts Deadlock in the Sandbox off the window's thread and says how far it is."""

from __future__ import annotations

import threading
import time
from typing import Any

from PySide6.QtCore import QObject, Signal

import sandbox


class GameTest(QObject):
    said = Signal(str)
    done = Signal(object, str)
    _over = Signal(object, object, object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.pid = 0
        self.error: BaseException | None = None
        self._run: sandbox.Run | None = None
        self._last: sandbox.Run | None = None
        self._over.connect(self._finish)

    def busy(self) -> bool:
        return self._run is not None

    def start(self, game: Any, hero: dict[str, Any], lone: bool = False, trial: bool = False) -> None:
        """`hero` {}: only the Sandbox, without a hero. `lone`: no mod was installed for this test, so the helper that picks the hero goes in alone, until the game is closed. `trial`: the mod itself is there only for this test."""
        self.stop()
        run = self._run = sandbox.Run(game, hero.get("id", ""))

        def say(text: str) -> None:
            if self._run is run:
                self.said.emit(text)

        def work() -> None:
            error: BaseException | None = None
            try:
                if lone:
                    sandbox.lone_in(game, say)
                run.start()
                if not run.wait(say):
                    return
            except Exception as exc:  # noqa: BLE001
                error = exc
            try:
                self._over.emit(run, hero, error)
            except RuntimeError:
                pass

        def all_of_it() -> None:
            work()
            late = time.monotonic() + (420 if trial and not run.pid else 0)
            while trial and self._last is run and not sandbox.pids() and time.monotonic() < late:
                time.sleep(2)
            while (lone or trial) and self._last is run and sandbox.pids():
                time.sleep(5)
            if (lone or trial) and self._last is run:
                sandbox.lone_out(game)

        self._last = run
        threading.Thread(target=all_of_it, name="dms_game", daemon=True).start()

    def stop(self) -> None:
        """No longer waits for the game. The game itself goes on."""
        if self._run:
            self.pid = self._run.pid or self.pid
            self._run.stop()
            self._run = None

    def _finish(self, run: sandbox.Run, hero: dict[str, Any], error: BaseException | None) -> None:
        if run is not self._run:
            return
        self._run, self.pid, self.error = None, run.pid or self.pid, error
        self.done.emit(hero, "" if error is None else type(error).__name__)

    def is_ours(self) -> bool:
        """The Deadlock that runs now was started by a test."""
        running = sandbox.pids()
        return bool(self.pid) and self.pid in running and len(running) == 1
