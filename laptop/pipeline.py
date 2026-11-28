"""Background worker: capture Remote Play ~3x/sec, OCR enabled regions, report results."""
from __future__ import annotations

import threading
import time
from typing import Callable

import numpy as np

from capture import WindowCapturer, crop_rel
from ocr import WinOcr, changed, thumb_signature

# Milestone 2: only the dialogue region is read.
ACTIVE_REGIONS = ["dialogue"]


class OcrWorker:
    def __init__(
        self,
        cfg: dict,
        on_status: Callable[[str], None],
        on_text: Callable[[str, str, np.ndarray], None],
        hwnd_provider: Callable[[], int | None] | None = None,
    ):
        self.hwnd_provider = hwnd_provider
        self.cfg = cfg
        self.on_status = on_status
        self.on_text = on_text  # (region, english_text, crop_bgr)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="ocr", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        ocr = WinOcr()
        cap = WindowCapturer(self.cfg.get("window_title", "chiaki-ng"), self.hwnd_provider)
        sigs: dict[str, np.ndarray | None] = {}
        interval = 1.0 / max(0.5, float(self.cfg.get("fps", 3)))
        last_status = ""

        def status(s: str) -> None:
            nonlocal last_status
            if s != last_status:
                last_status = s
                self.on_status(s)

        while not self._stop.is_set():
            t0 = time.time()
            if cap.mode == "none" and not cap.start():
                status("🔴 " + cap.error)
                self._stop.wait(2.0)
                continue
            if self.hwnd_provider and cap.mode != "none":
                want = self.hwnd_provider()
                if want and want != cap.src_hwnd:
                    cap.stop()  # Remote Play window changed (re-embedded) -> recapture
                    continue
            frame = cap.latest()
            if frame is None:
                status("🟡 " + (cap.error or "بانتظار أول صورة من Remote Play …"))
                if not cap.window_alive():
                    cap.stop()  # window gone -> search again
                self._stop.wait(1.0)
                continue
            h, w = frame.shape[:2]
            status(f"🟢 أقرأ الشاشة ({w}×{h}, {cap.mode})")
            for region in ACTIVE_REGIONS:
                rcfg = self.cfg["regions"][region]
                if not rcfg.get("enabled", True):
                    continue
                crop = crop_rel(frame, rcfg["rect"])
                if crop.size == 0:
                    continue
                sig = thumb_signature(crop)
                if not changed(sigs.get(region), sig):
                    continue  # same image as last time -> skip OCR
                sigs[region] = sig
                try:
                    text = ocr.read(crop)
                except Exception as e:  # noqa: BLE001
                    status(f"🔴 OCR error: {e}")
                    continue
                self.on_text(region, text, crop)
            self._stop.wait(max(0.0, interval - (time.time() - t0)))
        cap.stop()
        self.on_status("⏹️ متوقف")
