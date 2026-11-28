"""Capture the PS Remote Play window.

Primary: Windows Graphics Capture (windows-capture) - works even when the window is
behind other windows (not minimized). Fallback: mss screen grab of the window rect.
Frames are cropped to the window's client area (no title bar / borders) and returned
as BGR numpy arrays.
"""
from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes

import numpy as np

user32 = ctypes.windll.user32
dwmapi = ctypes.windll.dwmapi
try:
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # per-monitor v2: real pixels
except Exception:  # noqa: BLE001
    pass

DWMWA_EXTENDED_FRAME_BOUNDS = 9


def find_window(title: str) -> int | None:
    """Exact title match first, then 'contains' (case-insensitive)."""
    hwnd = user32.FindWindowW(None, title)
    if hwnd:
        return hwnd
    found: list[int] = []
    want = title.lower()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        if user32.IsWindowVisible(h):
            t = window_title(h)
            if t:
                if want in t.lower():
                    found.append(h)
                    return False
        return True

    user32.EnumWindows(cb, 0)
    return found[0] if found else None


def window_title(hwnd: int) -> str:
    # InternalGetWindowText reads the cached title WITHOUT sending WM_GETTEXT into the other
    # app (Sony's Remote Play crashes if poked with messages while it is still starting up).
    buf = ctypes.create_unicode_buffer(512)
    user32.InternalGetWindowText(hwnd, buf, 512)
    return buf.value


def is_minimized(hwnd: int) -> bool:
    return bool(user32.IsIconic(hwnd))


def _frame_bounds(hwnd: int) -> tuple[int, int, int, int]:
    r = wintypes.RECT()
    if dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r), ctypes.sizeof(r)) != 0:
        user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def client_rect_screen(hwnd: int) -> tuple[int, int, int, int]:
    """Client area in screen coords: (left, top, width, height)."""
    r = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    pt = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return pt.x, pt.y, r.right - r.left, r.bottom - r.top


def client_offset_in_frame(root: int, src: int | None = None) -> tuple[int, int, int, int]:
    """Where src's client area (default: root's) sits inside root's WGC frame: (x, y, w, h)."""
    fl, ft, _, _ = _frame_bounds(root)
    cx, cy, cw, ch = client_rect_screen(src or root)
    return cx - fl, cy - ft, cw, ch


def root_of(hwnd: int) -> int:
    return user32.GetAncestor(hwnd, 2) or hwnd  # GA_ROOT


def find_window_by_pid(pid: int, title_contains: str = "") -> int | None:
    found: list[int] = []
    want = title_contains.lower()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        p = wintypes.DWORD()
        user32.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and user32.IsWindowVisible(h) and want in window_title(h).lower():
            found.append(h)
            return False
        return True

    user32.EnumWindows(cb, 0)
    return found[0] if found else None


class WindowCapturer:
    """Keeps the latest frame of a window. Call latest() from any thread."""

    def __init__(self, title: str, hwnd_provider=None):
        self.title = title
        self.hwnd_provider = hwnd_provider  # callable -> source hwnd (e.g. embedded child) or None
        self.src_hwnd: int | None = None  # the Remote Play window (may be a child window)
        self.hwnd: int | None = None  # its top-level root, which WGC captures
        self.mode = "none"  # "wgc" | "mss" | "none"
        self.error = ""
        self._frame: np.ndarray | None = None
        self._frame_time = 0.0
        self._lock = threading.Lock()
        self._control = None
        self._mss = None

    # ---- lifecycle ----
    def start(self) -> bool:
        self.stop()
        src = self.hwnd_provider() if self.hwnd_provider else None
        src = src or find_window(self.title)
        if not src:
            self.error = "ما لقيت Remote Play — شغّله من تبويب Remote Play"
            return False
        self.src_hwnd = src
        self.hwnd = root_of(src)
        try:
            self._start_wgc()
            self.mode = "wgc"
        except Exception as e:  # noqa: BLE001
            self.error = f"WGC failed ({e}); using mss"
            self.mode = "mss"
        return True

    def stop(self) -> None:
        if self._control is not None:
            try:
                self._control.stop()
            except Exception:  # noqa: BLE001
                pass
        self._control = None
        self.mode = "none"
        with self._lock:
            self._frame = None

    def _start_wgc(self) -> None:
        from windows_capture import WindowsCapture

        cap = WindowsCapture(cursor_capture=False, draw_border=False, window_hwnd=self.hwnd)

        @cap.event
        def on_frame_arrived(frame, control):  # noqa: ARG001
            buf = frame.frame_buffer  # BGRA (h, w, 4)
            with self._lock:
                self._frame = buf[:, :, :3].copy()
                self._frame_time = time.time()

        @cap.event
        def on_closed():
            self.error = "نافذة Remote Play انقفلت"

        self._control = cap.start_free_threaded()

    def window_alive(self) -> bool:
        return bool(self.src_hwnd) and bool(user32.IsWindow(self.src_hwnd)) and root_of(self.src_hwnd) == self.hwnd

    # ---- frames ----
    def latest(self) -> np.ndarray | None:
        """Latest client-area frame (BGR) or None."""
        self.error = ""
        if not self.window_alive():
            self.error = "نافذة Remote Play مو موجودة"
            return None
        if is_minimized(self.hwnd):
            self.error = "نافذة Remote Play مصغّرة (Minimize) — رجّعها، تقدر تخليها ورا أي نافذة ثانية"
            return None
        if self.mode == "wgc":
            with self._lock:
                frame, t = self._frame, self._frame_time
            if frame is None:
                return None
            if time.time() - t > 3:
                # WGC only sends frames on change; a still frame is fine, keep using it.
                pass
            ox, oy, cw, ch = client_offset_in_frame(self.hwnd, self.src_hwnd)
            h, w = frame.shape[:2]
            if cw > 0 and ch > 0 and ox >= 0 and oy >= 0 and ox + cw <= w and oy + ch <= h:
                frame = frame[oy:oy + ch, ox:ox + cw]
            return frame
        if self.mode == "mss":
            return self._grab_mss()
        return None

    def _grab_mss(self) -> np.ndarray | None:
        import mss

        if self._mss is None:
            self._mss = mss.mss()
        x, y, w, h = client_rect_screen(self.src_hwnd)
        if w <= 0 or h <= 0:
            return None
        shot = self._mss.grab({"left": x, "top": y, "width": w, "height": h})
        return np.asarray(shot)[:, :, :3].copy()


def crop_rel(frame: np.ndarray, rect: list[float]) -> np.ndarray:
    """Crop with a relative rect [x, y, w, h] (0..1)."""
    h, w = frame.shape[:2]
    x0 = max(0, int(rect[0] * w))
    y0 = max(0, int(rect[1] * h))
    x1 = min(w, int((rect[0] + rect[2]) * w))
    y1 = min(h, int((rect[1] + rect[3]) * h))
    return frame[y0:y1, x0:x1]
