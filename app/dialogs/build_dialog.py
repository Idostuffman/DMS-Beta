"""Background Build / Install / Export ZIP Dialog."""

from __future__ import annotations

import os
import re
import time
from typing import Any, Callable

from PySide6.QtCore import QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QTextCursor
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

import compile_words
import modkit
from app.theme import C
from tools import help_book, taunt_studio_pipeline as pipe


SEEN: set[str] = set()


class Cancelled(Exception):
    pass


class BuildWorker(QThread):
    log_line = Signal(str)
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(self, action: str, manifest: dict[str, Any], job: Callable[[Callable[[str], None]], Any] | None = None) -> None:
        super().__init__()
        self.action = action
        self.manifest = manifest
        self.job = job
        self.cancelled = False

    def log(self, line: str, last_step: bool = False) -> None:
        """The engine reports between its steps, which are the safe places to stop; the last step (installing) always finishes."""
        if self.cancelled and not last_step:
            raise Cancelled
        self.log_line.emit(line)

    def run(self) -> None:
        try:
            if self.job:
                out = self.job(self.log)
            elif self.action == "build":
                out = pipe.build_mod_from_manifest(self.manifest, log_cb=self.log_line.emit)
            elif self.action == "install":
                out = pipe.install_to_deadlock(self.manifest, log_cb=self.log_line.emit)
            elif self.action == "export_zip":
                out = pipe.export_share_zip(self.manifest, log_cb=self.log_line.emit)
            else:
                raise ValueError(f"Unknown action: {self.action}")
            self.finished_ok.emit(str(out))
        except Cancelled:
            self.failed.emit("")
        except Exception as exc:
            exc = modkit.disk_full(exc) or exc
            self.error = exc
            self.failed.emit(str(exc) or type(exc).__name__)


class LogWindow(QDialog):
    """All that the compiler said, to read and to pass on."""

    def __init__(self, text: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("The full log")
        self.resize(900, 600)
        root = QVBoxLayout(self)
        self.text = QPlainTextEdit(text)
        self.text.setReadOnly(True)
        self.text.setStyleSheet("font-family: Consolas, monospace; font-size: 8.5pt;")
        root.addWidget(self.text, 1)
        btns = QHBoxLayout()
        btns.addStretch(1)
        self.btn_copy = QPushButton("Copy all")
        self.btn_copy.setToolTip("To paste it where you ask for help. Your name and private folders are taken out")
        self.btn_copy.clicked.connect(self._copy)
        btns.addWidget(self.btn_copy)
        self.btn_folder = QPushButton("Open folder")
        self.btn_folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(compile_words.FOLDER))))
        btns.addWidget(self.btn_folder)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        btns.addWidget(close)
        root.addLayout(btns)

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(help_book.scrub(self.text.toPlainText(), help_book.folders(pipe.load_manifest())))
        self.btn_copy.setText("Copied")


class BuildDialog(QDialog):
    def __init__(self, action: str, manifest: dict[str, Any], parent=None, job: Callable[[Callable[[str], None]], Any] | None = None,
                 title: str = "", done_text: str = "", then: str = "", go_on: bool = False) -> None:
        """`job(log)` runs instead of one of the taunt actions; it can be cancelled between its steps. `then`: a button for the next step, shown"""
        super().__init__(parent)
        self.done_text = done_text
        self.ok = self.chosen = False
        self.said = ""
        self.notes: list[str] = []
        self.go_on = go_on
        titles = {
            "build": "Building Deadlock Mod VPK",
            "install": "Building & Installing to Deadlock",
            "export_zip": "Exporting Shareable Mod ZIP",
        }
        self.setWindowTitle(title or titles.get(action, "Building"))
        self.title = title or "Building"
        self.resize(700, 440)

        root = QVBoxLayout(self)
        self.lbl_status = QLabel(title or "Running compiler pipeline")
        self.lbl_status.setWordWrap(True)
        self.lbl_status.setStyleSheet("font-weight: 700; color: #f0a040;")
        root.addWidget(self.lbl_status)

        self.console = QPlainTextEdit()
        self.console.setReadOnly(True)
        self.console.setStyleSheet("font-family: Consolas, monospace; font-size: 8.5pt;")
        root.addWidget(self.console, 1)
        self.bar = QProgressBar(textVisible=False)
        self.bar.setRange(0, 0)
        self.bar.setFixedHeight(8)
        self.bar.setStyleSheet(f"QProgressBar {{ background: {C['list']}; border: none; }} QProgressBar::chunk {{ background: {C['accent']}; }}")
        root.addWidget(self.bar)

        btns = QHBoxLayout()
        btns.addStretch(1)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setVisible(job is not None)
        self.btn_cancel.clicked.connect(self._cancel)
        btns.addWidget(self.btn_cancel)
        self.btn_then = QPushButton(then, objectName="PrimaryBtn")
        self.btn_then.hide()
        self.btn_then.clicked.connect(self._then)
        btns.addWidget(self.btn_then)
        self.btn_log = QPushButton("Show the full log")
        self.btn_log.setToolTip("All that the game's compiler said")
        self.btn_log.hide()
        self.btn_log.clicked.connect(self._show_log)
        btns.addWidget(self.btn_log)
        self.btn_help = QPushButton("Help with this")
        self.btn_help.setToolTip("What this means and what to do, step by step")
        self.btn_help.hide()
        self.btn_help.clicked.connect(self._help)
        btns.addWidget(self.btn_help)
        self.btn_open = QPushButton("Open folder")
        self.btn_open.hide()
        btns.addWidget(self.btn_open)
        self.btn_close = QPushButton("Close")
        self.btn_close.setEnabled(False)
        self.btn_close.clicked.connect(self.accept)
        btns.addWidget(self.btn_close)
        root.addLayout(btns)

        self.began = time.time()
        self.worker = BuildWorker(action, manifest, job)
        self.worker.log_line.connect(self._line)
        self.worker.finished_ok.connect(self._on_ok)
        self.worker.failed.connect(self._on_err)
        self.worker.start()

    def reject(self) -> None:
        if not self.worker.isRunning():
            super().reject()
        elif self.worker.job:
            self._cancel()

    def _line(self, line: str) -> None:
        """How far it is goes above the list of steps, everything else into it."""
        if line.startswith(modkit.LOOK) and line not in self.notes:
            self.notes.append(line)
        if not re.fullmatch(modkit.STEP.format(r"\d+", r"\d+"), line):
            self.console.appendPlainText(line)
        elif not self.worker.cancelled:
            self.lbl_status.setText(f"{self.title}. {line}")

    def _cancel(self) -> None:
        self.worker.cancelled = True
        self.btn_cancel.setEnabled(False)
        self.lbl_status.setText("Stopping after the current step")

    def _show_log(self) -> None:
        LogWindow(compile_words.since(self.began), self).open()

    def _offer_help(self) -> None:
        """About just this; it takes the place of the general button."""
        self.btn_help.show()
        if stuck := getattr(self, "b_stuck", None):
            stuck.hide()

    def _help(self) -> None:
        from app import help_window
        help_window.open_help(self, help_book.problem_of("\n".join(self.notes) if self.ok else self.said))

    def _then(self) -> None:
        self.chosen = True
        self.accept()

    def _on_ok(self, out_path: str) -> None:
        self.ok = True
        self.bar.hide()
        self.btn_then.setVisible(bool(self.btn_then.text()))
        self.btn_cancel.hide()
        if os.path.isfile(out_path):
            self.btn_open.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(os.path.abspath(out_path)))))
            self.btn_open.show()
        self.lbl_status.setText(self.done_text or f"Completed: {out_path}")
        self.lbl_status.setStyleSheet("font-weight: 700; color: #4cc27a;")
        self.btn_close.setEnabled(True)
        new = [n for n in self.notes if n not in SEEN]
        SEEN.update(new)
        if self.notes:
            self.console.appendPlainText("\n" + "\n\n".join(self.notes))
            self._offer_help()

            self.btn_log.setVisible(bool(compile_words.since(self.began)))
            self.console.moveCursor(QTextCursor.MoveOperation.End)
            self.lbl_status.setText(f"{self.lbl_status.text()} But look at the {'point' if len(self.notes) == 1 else f'{len(self.notes)} points'} at the end of the list.")
        if self.go_on and not new:
            self.worker.wait()
            self.accept()
        elif self.go_on:
            self.btn_close.setText("Go on")

    def _on_err(self, err: str) -> None:
        self.btn_cancel.hide()
        self.bar.hide()
        self.lbl_status.setText("That didn't work. The reason is at the end of the list." if err else "Cancelled. Nothing was changed in Deadlock.")
        self.lbl_status.setStyleSheet("font-weight: 700; color: #e85858;")
        if err:
            exc = getattr(self.worker, "error", None)
            if exc is not None and not isinstance(exc, RuntimeError):
                known = help_book.for_error(exc)
                err = f"{known.what}\n{known.then}" if known else f"The studio doesn't know this problem. Build once more. If it happens again, copy a help report for somebody who helps you.\n{type(exc).__name__}: {err}"
            self.said = err
            help_book.remember(exc if exc is not None else err)
            self._offer_help()

            self.console.appendPlainText(f"\n{err}")
            self.console.moveCursor(QTextCursor.MoveOperation.End)
            self.btn_log.setVisible(bool(compile_words.since(self.began)))
        self.btn_close.setEnabled(True)
