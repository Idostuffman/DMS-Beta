"""Starts Deadlock Modding Studio. With --editor it opens only the Animation Editor (the older taunt window)."""

from __future__ import annotations

import sys
from pathlib import Path

_RUNNING = None
ROOT = Path(__file__).resolve().parent
TOOLS = ROOT / "tools"
for p in (str(ROOT), str(TOOLS)):
    if p not in sys.path:
        sys.path.insert(0, p)


def tell(exc: BaseException) -> None:
    """The studio has no console, so an error before its window is there would look like nothing happened at all."""
    import ctypes
    import os
    import traceback
    installed = (ROOT / "installed.json").is_file()
    file = Path(os.environ.get("DMS_HOME") or (Path(os.environ.get("LOCALAPPDATA", ROOT)) / "DeadlockStudio" if installed else ROOT / "tools" / "cache")) / "start_error.txt"
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("".join(traceback.format_exception(exc)), encoding="utf-8")
        more = f"The details are in this file:\n{file}"
    except OSError:
        more = str(exc)
    if sys.platform == "win32" and "DMS_QUIET" not in os.environ:
        ctypes.windll.user32.MessageBoxW(None, f"Deadlock Modding Studio could not start. Your mods are safe.\n\n{exc}\n\n{more}", "Deadlock Modding Studio", 0x10)


try:
    from PySide6.QtGui import QSurfaceFormat
    from PySide6.QtWidgets import QApplication, QMessageBox

    from app.icons import app_icon
    from app.recovery import Lock
    from app.theme import APP_QSS
    from tools import places
except Exception as _exc:  # noqa: BLE001
    tell(_exc)
    raise SystemExit(1) from _exc

LOCK = places.CACHE / "studio.lock"


def _elsewhere() -> None:
    """Save windows open where the program runs, and an update empties the program's own folder."""
    import os
    from PySide6.QtCore import QStandardPaths
    for at in (QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation), str(Path.home())):
        try:
            os.chdir(at)
            return
        except OSError:
            continue


def launch_desktop_app() -> int:
    global _RUNNING
    fmt = QSurfaceFormat()
    fmt.setDepthBufferSize(24)
    fmt.setSamples(4)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CompatibilityProfile)
    QSurfaceFormat.setDefaultFormat(fmt)

    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DeadlockModdingStudio")
        if places.INSTALLED:
            _elsewhere()
            _RUNNING = ctypes.windll.kernel32.CreateMutexW(None, False, "DeadlockModdingStudio")
    app = QApplication(sys.argv)
    app.setWindowIcon(app_icon())
    app.setApplicationName("Deadlock Modding Studio")
    app.setStyleSheet(APP_QSS)
    from app import help_window
    help_window.start(app)

    lock = Lock(LOCK)
    try:
        free = lock.take()
    except OSError:
        free = True
    if not free:
        b = QMessageBox.StandardButton
        if QMessageBox.question(None, "Already open", "Deadlock Modding Studio is open already. A second window can overwrite what you change in the first one.\n\nOpen it anyway?",
                                b.Yes | b.No, b.No) != b.Yes:
            return 0

    if "--editor" in sys.argv:
        from app.main_window import MainWindow as Window
    else:
        from app.mod_window import ModWindow as Window
        if places.INSTALLED:
            from app import move_window
            move_window.ask_once()
    win = Window()
    win.showMaximized()
    if "--editor" not in sys.argv:
        from app import recovery, start_window
        if start_window.wanted() and not recovery.lost():
            win.open_start()
    return app.exec()


if __name__ == "__main__":
    try:
        code = launch_desktop_app()
    except Exception as exc:  # noqa: BLE001
        tell(exc)
        code = 1
    raise SystemExit(code)
