"""Global hotkey (default F8) that works even when the app is in the background."""
from __future__ import annotations

import ctypes
import threading
from ctypes import wintypes

from PySide6.QtCore import QObject, Signal

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
WM_HOTKEY, WM_QUIT, MOD_NOREPEAT = 0x0312, 0x0012, 0x4000
VK_F8 = 0x77


class GlobalHotkey(QObject):
    triggered = Signal()

    def __init__(self, vk: int = VK_F8, parent=None):
        super().__init__(parent)
        self.vk = vk
        self.ok = False
        self._tid = 0
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self) -> None:
        self._tid = kernel32.GetCurrentThreadId()
        self.ok = bool(user32.RegisterHotKey(None, 1, MOD_NOREPEAT, self.vk))
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                self.triggered.emit()
        user32.UnregisterHotKey(None, 1)

    def stop(self) -> None:
        if self._tid:
            user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
