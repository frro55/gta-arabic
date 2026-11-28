"""Embeds the official PS Remote Play window inside our app, kept at 16:9."""
from __future__ import annotations

import ctypes
import os
import subprocess

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QWindow
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from capture import find_window, find_window_by_pid

user32 = ctypes.windll.user32


class AspectStage(QWidget):
    """Black area that keeps its child at 16:9, centered (so regions map 1:1 to the TV)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("background:#000;")
        self.child: QWidget | None = None

    def set_child(self, w: QWidget | None) -> None:
        self.child = w
        if w is not None:
            w.setParent(self)
            w.show()
            self._fit()

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._fit()

    def _fit(self) -> None:
        if self.child is None:
            return
        W, H = self.width(), self.height()
        w = min(W, int(H * 16 / 9))
        h = int(w * 9 / 16)
        self.child.setGeometry((W - w) // 2, (H - h) // 2, w, h)


class RemotePlayHost(QWidget):
    def __init__(self, cfg: dict, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.hwnd: int | None = None
        self._qwin: QWindow | None = None
        self._container: QWidget | None = None
        self._proc: subprocess.Popen | None = None
        self._tries = 0

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        top = QHBoxLayout()
        self.launch_btn = QPushButton("تشغيل Remote Play")
        self.launch_btn.setObjectName("Primary")
        self.launch_btn.clicked.connect(self.launch)
        top.addWidget(self.launch_btn)
        self.status = QLabel("اضغط تشغيل، وسجّل دخول بحساب PlayStation من داخل النافذة.")
        top.addWidget(self.status, 1)
        lay.addLayout(top)
        self.stage = AspectStage()
        lay.addWidget(self.stage, 1)
        self.ocr_line = QLabel("")
        self.ocr_line.setLayoutDirection(Qt.LeftToRight)
        self.ocr_line.setObjectName("Secondary")
        lay.addWidget(self.ocr_line)

        self._poll = QTimer(self)
        self._poll.setInterval(500)
        self._poll.timeout.connect(self._try_embed)
        self._watch = QTimer(self)
        self._watch.setInterval(2000)
        self._watch.timeout.connect(self._check_alive)
        self._watch.start()

    # --- public ---
    def source_hwnd(self) -> int | None:
        h = self.hwnd
        return h if h and user32.IsWindow(h) else None

    def launch(self) -> None:
        if self.source_hwnd():
            self.status.setText("Remote Play شغّال ✅")
            return
        existing = find_window(self.cfg.get("window_title", "PS Remote Play"))
        if not existing:
            path = self.cfg.get("remoteplay_path", "")
            if not os.path.exists(path):
                self.status.setText(f"ما لقيت PS Remote Play في: {path}")
                return
            self._proc = subprocess.Popen([path], cwd=os.path.dirname(path))
        self.status.setText("جاري تشغيل Remote Play …")
        self._tries = 0
        self._poll.start()

    def shutdown(self) -> None:
        """On app exit: close chiaki if we started it, otherwise give its window back."""
        h = self.source_hwnd()
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
        elif h:
            user32.SetParent(h, None)
            user32.ShowWindow(h, 5)

    # --- internals ---
    def _try_embed(self) -> None:
        self._tries += 1
        h = None
        title = self.cfg.get("window_title", "PS Remote Play")
        if self._proc and self._proc.poll() is None:
            if find_window_by_pid(self._proc.pid, "Microsoft .NET Framework"):
                self._poll.stop()
                self.status.setText("⚠️ برنامج سوني طاح عند التشغيل (خطأ داخلي في PS Remote Play)")
                return
            h = find_window_by_pid(self._proc.pid, title)
        h = h or find_window(title)
        if h:
            self._poll.stop()
            self._embed(h)
        elif self._tries > 60:
            self._poll.stop()
            self.status.setText("Remote Play ما فتح — جرّب مرة ثانية")

    def _embed(self, h: int) -> None:
        self.hwnd = h
        self._qwin = QWindow.fromWinId(h)
        self._container = QWidget.createWindowContainer(self._qwin, self.stage)
        self._container.setFocusPolicy(Qt.StrongFocus)
        self.stage.set_child(self._container)
        self.status.setText("Remote Play شغّال داخل البرنامج ✅")

    def _check_alive(self) -> None:
        if self.hwnd and not user32.IsWindow(self.hwnd):
            self.hwnd = None
            if self._container is not None:
                self._container.deleteLater()
            self._container = None
            self._qwin = None
            self.stage.set_child(None)
            self.status.setText("Remote Play انقفل — اضغط تشغيل")
