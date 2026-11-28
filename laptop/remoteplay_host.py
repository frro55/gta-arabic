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
        self.native = NativeHost()
        self.stage.set_child(self.native)
        self.active = self.native
        self._orig_style = 0
        self._orig_exstyle = 0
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

    def capture_hwnd(self) -> int | None:
        """What the OCR captures: the host box currently holding Sony's window (exact, DPI-aware)."""
        return int(self.active.winId()) if self.source_hwnd() and self.active.hwnd else None

    def state(self) -> str:
        """'on' (inside us) | 'starting' | 'off'."""
        if self.source_hwnd():
            return "on"
        return "starting" if (self._poll.isActive() or sony_running()) else "off"

    def launch(self) -> None:
        if self.source_hwnd():
            self.status.setText("Remote Play شغّال ✅")
            return
        if self._poll.isActive():
            return  # already starting - never open a second copy
        existing = largest_window(self.cfg.get("window_title", "PS Remote Play"))
        if not existing and not sony_running():
            path = self.cfg.get("remoteplay_path", "")
            if not os.path.exists(path):
                self.status.setText(f"ما لقيت PS Remote Play في: {path}")
                return
            start_like_user(path)
            self._proc = None
        self.status.setText("جاري تشغيل Remote Play …")
        self._tries = 0
        self._poll.start()

    def shutdown(self) -> None:
        """On app exit: give the Remote Play window back to Windows (keep the stream alive)."""
        self._release()

    # --- internals ---
    def _settled(self, cand: int | None) -> bool:
        """Only grab Sony's window after it has been the same, visible and responsive for a few
        seconds. Moving/resizing it while Sony is still starting makes Sony crash (NullReference)."""
        import time
        if not cand or user32.IsHungAppWindow(cand):
            self._cand, self._cand_since = None, 0.0
            return False
        if cand != getattr(self, "_cand", None):
            self._cand, self._cand_since = cand, time.time()
            return False
        return time.time() - self._cand_since >= SETTLE_SECONDS

    def _try_embed(self) -> None:
        self._tries += 1
        title = self.cfg.get("window_title", "PS Remote Play")
        dismiss_sony_error()
        h = largest_window(title)
        if h and self._settled(h):
            self._poll.stop()
            self._embed(h)
        elif h:
            self.status.setText("Remote Play يجهز…")
        elif self._tries > 240:  # 2 minutes (Sony + login can be slow)
            self._poll.stop()
            self.status.setText("Remote Play ما فتح — جرّب مرة ثانية")

    def _embed(self, h: int) -> None:
        self.hwnd = h
        self._orig_style = _get_long(h, GWL_STYLE)
        self._orig_exstyle = _get_long(h, GWL_EXSTYLE)
        style = (self._orig_style & ~(WS_POPUP | WS_CAPTION | WS_THICKFRAME | WS_SYSMENU | WS_MINIMIZEBOX
                                      | WS_MAXIMIZEBOX | WS_MINIMIZE | WS_MAXIMIZE)) | WS_CHILD | WS_VISIBLE
        exstyle = self._orig_exstyle & ~(WS_EX_APPWINDOW | WS_EX_WINDOWEDGE | WS_EX_DLGMODALFRAME | WS_EX_CLIENTEDGE)
        _set_long(h, GWL_STYLE, style)
        _set_long(h, GWL_EXSTYLE, exstyle)
        user32.SetParent(h, int(self.active.winId()))
        user32.SetWindowPos(h, 0, 0, 0, 0, 0, SWP_FRAMECHANGED | SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER)
        self.active.hwnd = h
        self.active.fit()
        self.status.setText("Remote Play شغّال داخل البرنامج ✅")

    def _release(self) -> None:
        h = self.source_hwnd()
        if not h:
            return
        self.native.hwnd = None
        user32.SetParent(h, None)
        _set_long(h, GWL_STYLE, self._orig_style or (WS_OVERLAPPEDWINDOW | WS_VISIBLE))
        _set_long(h, GWL_EXSTYLE, self._orig_exstyle)
        user32.SetWindowPos(h, 0, 100, 100, 1280, 760, SWP_FRAMECHANGED | SWP_NOZORDER)
        user32.ShowWindow(h, 5)
        self.hwnd = None

    def _check_alive(self) -> None:
        """Keep Sony's window inside us. Sony sometimes rebuilds/pops out its window (e.g. when the
        stream starts), so every 2 s grab whatever its current main window is."""
        title = self.cfg.get("window_title", "PS Remote Play")
        dismiss_sony_error()
        h = self.source_hwnd()
        host = int(self.native.winId())
        if h and user32.GetParent(h) != host:
            h = None  # popped out / reparented by Sony
        cand = largest_window(title)  # a visible top-level Sony window = not inside us
        if cand and cand != h:
            if self._settled(cand):
                self._embed(cand)
            return
        if not h and self.hwnd:
            self.hwnd = None
            self.native.hwnd = None
            self.status.setText("Remote Play انقفل — اضغط تشغيل")
        elif h:
            self.active.fit()  # Sony's app sometimes resizes itself


# ---- Win32 helpers ----
GWL_STYLE, GWL_EXSTYLE = -16, -20
WS_CHILD, WS_VISIBLE, WS_POPUP = 0x40000000, 0x10000000, 0x80000000
WS_CAPTION, WS_THICKFRAME, WS_SYSMENU = 0x00C00000, 0x00040000, 0x00080000
WS_MINIMIZEBOX, WS_MAXIMIZEBOX, WS_MINIMIZE, WS_MAXIMIZE = 0x00020000, 0x00010000, 0x20000000, 0x01000000
WS_OVERLAPPEDWINDOW = 0x00CF0000
WS_EX_APPWINDOW, WS_EX_WINDOWEDGE, WS_EX_DLGMODALFRAME, WS_EX_CLIENTEDGE = 0x40000, 0x100, 0x1, 0x200
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_FRAMECHANGED = 0x1, 0x2, 0x4, 0x20

user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
user32.SetParent.argtypes = [ctypes.c_void_p, ctypes.c_void_p]


def _get_long(h: int, idx: int) -> int:
    return user32.GetWindowLongPtrW(h, idx) & 0xFFFFFFFF


def _set_long(h: int, idx: int, v: int) -> None:
    v &= 0xFFFFFFFF
    if v >= 0x80000000:
        v -= 0x100000000  # signed 32-bit for the LONG_PTR
    user32.SetWindowLongPtrW(h, idx, v)


def largest_window(title: str) -> int | None:
    """Biggest visible top-level window whose title contains `title` (skips tiny helper windows).
    Never sends messages to the other app (see capture.window_title)."""
    from ctypes import wintypes

    from capture import window_title
    best, best_area = None, 120 * 20
    want = title.lower()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        nonlocal best, best_area
        if user32.IsWindowVisible(h):
            t = window_title(h)
            if want in t.lower() and "ترجمة" not in t:
                r = wintypes.RECT()
                user32.GetWindowRect(h, ctypes.byref(r))
                area = (r.right - r.left) * (r.bottom - r.top)
                if area > best_area:
                    best, best_area = h, area
        return True

    user32.EnumWindows(cb, 0)
    return best


SETTLE_SECONDS = 3.0

_FOREIGN_ENV = ("CLAUDE", "ANTHROPIC", "GIT_", "NODE_", "PYTHON", "QT_", "COMPLUS_", "DOTNET_", "__COMPAT")


def start_like_user(path: str) -> None:
    """Start Sony's Remote Play exactly like a double-click: through Windows Explorer (outside our
    process tree / job) and with a clean environment. Falls back to a clean direct start."""
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(_FOREIGN_ENV) and k not in ("NoDefaultCurrentDirectoryInExePath", "CLAUDECODE")}
    try:
        subprocess.Popen(["explorer.exe", path], env=env, cwd=os.path.dirname(path))
        return
    except OSError:
        pass
    flags = 0x01000000 | 0x00000008  # CREATE_BREAKAWAY_FROM_JOB | DETACHED_PROCESS
    try:
        subprocess.Popen([path], cwd=os.path.dirname(path), env=env, creationflags=flags)
    except OSError:
        subprocess.Popen([path], cwd=os.path.dirname(path), env=env)


def dismiss_sony_error() -> bool:
    """Sony's Remote Play sometimes shows a .NET 'NullReferenceException' box while starting and works
    fine after 'Continue'. Press 'Continue' for the user so they never see it."""
    from ctypes import wintypes

    from capture import window_title
    pressed = False
    dialogs: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def top(h, _):
        if user32.IsWindowVisible(h) and window_title(h) == "Microsoft .NET Framework":
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
            if _exe_name(pid.value).lower() == "remoteplay.exe":
                dialogs.append(h)
        return True

    user32.EnumWindows(top, 0)
    for dlg in dialogs:
        buttons: list[tuple[int, str]] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def child(h, _):
            cls = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(h, cls, 64)
            if "BUTTON" in cls.value.upper():
                buttons.append((h, window_title(h)))
            return True

        user32.EnumChildWindows(dlg, child, 0)
        for h, text in buttons:
            if "متابعة" in text or "continue" in text.lower():
                user32.PostMessageW(h, 0x00F5, 0, 0)  # BM_CLICK
                pressed = True
                break
    return pressed


def _exe_name(pid: int) -> str:
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(520)
        size = ctypes.c_ulong(520)
        if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value)
        return ""
    finally:
        k32.CloseHandle(h)


def sony_running() -> bool:
    """Is any RemotePlay.exe process alive? (so we never start a second copy)."""
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq RemotePlay.exe", "/NH"],
                             capture_output=True, text=True, timeout=3,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        return "RemotePlay.exe" in out
    except Exception:  # noqa: BLE001
        return False


class NativeHost(QWidget):
    """A native child HWND that hosts the foreign window and keeps it filling this widget."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_NativeWindow, True)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("background:#000;")
        self.hwnd: int | None = None
        # never paint over the embedded window
        h = int(self.winId())
        user32.SetWindowLongPtrW(h, -16, user32.GetWindowLongPtrW(h, -16) | 0x02000000)  # WS_CLIPCHILDREN

    def fit(self) -> None:
        if self.hwnd and user32.IsWindow(self.hwnd):
            from ctypes import wintypes
            r = wintypes.RECT()
            user32.GetClientRect(int(self.winId()), ctypes.byref(r))  # physical pixels
            user32.MoveWindow(self.hwnd, 0, 0, r.right, r.bottom, True)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self.fit()