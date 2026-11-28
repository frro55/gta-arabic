"""Background worker: capture Remote Play ~3x/sec, OCR regions, translate stable text, send to TV."""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from typing import Callable

import numpy as np

import config
from capture import WindowCapturer, crop_rel
from ocr import WinOcr, changed, preprocess_bright, preprocess_otsu, thumb_signature
from translator import Translator

ACTIVE_REGIONS = ["dialogue", "notification", "phone"]
CLEAR_AFTER = 1.0  # seconds of empty region before clearing the TV


def similar(a: str, b: str, th: float = 0.88) -> bool:
    if not a or not b:
        return a == b
    return SequenceMatcher(None, a.lower(), b.lower()).ratio() >= th


class _RegionState:
    def __init__(self):
        self.sig: np.ndarray | None = None
        self.prev = ""          # last OCR read
        self.stable = 0         # consecutive similar reads
        self.sent = ""          # last English text sent to TV
        self.empty_since: float | None = None


class OcrWorker:
    def __init__(
        self,
        cfg: dict,
        on_status: Callable[[str], None],
        on_text: Callable[[str, str, np.ndarray, np.ndarray], None],
        hwnd_provider: Callable[[], int | None] | None = None,
        send: Callable[[dict], None] | None = None,
        on_translation: Callable[[str, str, str], None] | None = None,
    ):
        self.cfg = cfg
        self.on_status = on_status
        self.on_text = on_text  # (region, english, crop) - every OCR result
        self.hwnd_provider = hwnd_provider
        self.send = send or (lambda m: None)
        self.on_translation = on_translation or (lambda r, en, ar: None)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._pool = ThreadPoolExecutor(max_workers=1)
        self._translator: Translator | None = None
        self._translator_sig = ""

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

    # --- translation (off the capture thread) ---
    def _translate_and_send(self, region: str, en: str) -> None:
        try:
            sig = repr(self.cfg.get("translator"))
            if self._translator is None or sig != self._translator_sig:
                self._translator = Translator(self.cfg)
                self._translator_sig = sig
            ar, _cached = self._translator.translate(en)
        except Exception as e:  # noqa: BLE001
            self.on_status(f"🟡 الترجمة فشلت: {type(e).__name__}")
            return
        if self._translator.last_error:
            self.on_status("🟡 Gemini ما رد — استخدمت Google مؤقتاً")
        if ar:
            self.send(config.update_message(self.cfg, region, ar))
            self.on_translation(region, en, ar)

    def _run(self) -> None:
        ocr = WinOcr()
        cap = WindowCapturer(self.cfg.get("window_title", "PS Remote Play"), self.hwnd_provider)
        states = {r: _RegionState() for r in ("dialogue", "notification", "phone")}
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
                    cap.stop()
                    continue
            frame = cap.latest()
            if frame is None:
                status("🟡 " + (cap.error or "بانتظار صورة Remote Play …"))
                if not cap.window_alive():
                    cap.stop()
                self._stop.wait(1.0)
                continue
            h, w = frame.shape[:2]
            status(f"🟢 تقرأ الشاشة ({w}×{h})")
            now = time.time()
            for region in ACTIVE_REGIONS:
                rcfg = self.cfg["regions"][region]
                st = states[region]
                if not rcfg.get("enabled", True):
                    continue
                crop = crop_rel(frame, rcfg["rect"])
                if crop.size == 0:
                    continue
                sig = thumb_signature(crop)
                if changed(st.sig, sig):
                    st.sig = sig
                    try:
                        text = ocr.read(crop, self.cfg["ocr"]["mode"], self.cfg["ocr"]["bright_min"])
                    except Exception as e:  # noqa: BLE001
                        status(f"🔴 OCR error: {e}")
                        continue
                    o = self.cfg["ocr"]
                    proc = preprocess_otsu(crop) if o["mode"] == "box" else preprocess_bright(crop, o["bright_min"])
                    self.on_text(region, text, crop, proc)
                    st.stable = st.stable + 1 if similar(text, st.prev) else 1
                    st.prev = text
                else:
                    text = st.prev  # same picture -> same text
                    st.stable += 1

                if not text:
                    st.empty_since = st.empty_since or now
                    if st.sent and now - st.empty_since >= CLEAR_AFTER:
                        self.send({"type": "clear", "region": region})
                        st.sent = ""
                    continue
                st.empty_since = None
                if st.stable >= 2 and not similar(text, st.sent):
                    st.sent = text
                    self._pool.submit(self._translate_and_send, region, text)
            self._stop.wait(max(0.0, interval - (time.time() - t0)))
        cap.stop()
        for region in ACTIVE_REGIONS:
            self.send({"type": "clear", "region": region})
        try:
            self.on_status("⏹️ متوقف")
        except RuntimeError:
            pass  # window already closed
